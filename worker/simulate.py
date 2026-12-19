"""Synthetic Delhi-style network + faulty GTFS-RT feed. Spec: docs/SIMULATOR.md (step 2; backfill in step 3).

CLI:
    python -m worker.simulate gtfs --out data
    python -m worker.simulate serve --port 8090
    python -m worker.simulate backfill --days 7
"""
from __future__ import annotations

import argparse
import heapq
import json
import threading
import time
import zipfile
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
from google.transit import gtfs_realtime_pb2

from worker import geo
from worker.config import settings
from worker.feed_source import FetchResult
from worker.timeutil import gtfs_time_to_s, hhmm_to_s, hour_of_day_np, service_date, ts_at

PROFILES = {  # SIMULATOR.md §2: round-robin good, fair, poor. blackouts: (count range, daily chance, minutes)
    "good": dict(dispatch_sigma_s=30, bunch_share=0.0, bunch_shift=0.0, cancel_share=0.0,
                 blackouts=((0, 0), 0.0, (0, 0)), ping_gap_chance=0.03, speed_kmh=(20, 22)),
    "fair": dict(dispatch_sigma_s=120, bunch_share=0.15, bunch_shift=0.6, cancel_share=0.03,
                 blackouts=((1, 1), 1.0, (20, 40)), ping_gap_chance=0.08, speed_kmh=(16, 19)),
    "poor": dict(dispatch_sigma_s=300, bunch_share=0.40, bunch_shift=0.8, cancel_share=0.06,
                 blackouts=((3, 5), 1.0, (45, 90)), ping_gap_chance=0.35, speed_kmh=(13, 16)),
}
HOUR_FACTOR = {**{h: 0.85 for h in (0, 1, 2, 3, 4, 5, 6, 7)}, **{h: 1.45 for h in (8, 9, 10)},
               **{h: 1.10 for h in range(11, 17)}, **{h: 1.55 for h in range(17, 21)},
               **{h: 0.95 for h in (21, 22, 23)}}
_HF = np.array([HOUR_FACTOR[h] for h in range(24)])
WEEKDAY_HEADWAYS_MIN = (6, 8, 10, 12, 15)
WEEKEND_HEADWAY_X = 1.5
SCHEDULE_SPEED_KMH = 18.0   # constant-speed timetable, reproducing the OTD caveat
STOPS_RANGE = (14, 24)
SPACING_M = (450, 900)
TURN_DEG = 25
SHAPE_JITTER_M = 40
DWELL_S = (15, 40)
LAYOVER_S = 300
# §4 faults
DUP_PROB, DUP_PROB_BAD_HOUR = 0.04, 0.30
LAG_S, LAG_BAD_S, LAG_BAD_MIN = (8, 25), (60, 200), 40
STALE_SHARE, STALE_BACK_S = 0.01, (180, 600)
GAP_S = (120, 360)
MISSING_TRIP_SHARE = 0.04
INVALID_SHARE = 0.003
LATENCY_MS = (80, 400)

LOCALITIES = ("Lajpat Nagar", "Saket", "Karol Bagh", "Rajouri Garden", "Janakpuri", "Dwarka", "Rohini",
              "Pitampura", "Mayur Vihar", "Laxmi Nagar", "Nehru Place", "Kalkaji", "Okhla", "Vasant Kunj",
              "Munirka", "Green Park", "Hauz Khas", "Malviya Nagar", "Patel Nagar", "Paschim Vihar",
              "Shahdara", "Preet Vihar", "Mehrauli", "Chanakyapuri", "Sarojini Nagar", "Uttam Nagar",
              "Shalimar Bagh", "Model Town", "Civil Lines", "Badarpur", "Sangam Vihar", "Narela")
STOP_TYPES = ("Market", "Metro Gate 1", "Metro Gate 2", "Bus Terminal", "Depot", "Chowk", "Crossing",
              "Hospital", "Police Station", "School", "Mod", "Village", "Red Light", "Community Centre")


@dataclass
class Network:
    routes: pd.DataFrame
    stops: pd.DataFrame
    trips: pd.DataFrame
    stop_times: pd.DataFrame
    shapes: pd.DataFrame
    calendar: pd.DataFrame
    profiles: dict[str, str]            # route_id -> good | fair | poor
    headway_min: dict[str, int] = field(default_factory=dict)        # weekday headway
    speed_kmh: dict[str, float] = field(default_factory=dict)        # true base speed


@dataclass
class TripPlan:
    trip_id: str
    route_id: str
    vehicle_id: str
    send_trip_id: bool
    t: np.ndarray        # int64 unix seconds, one per 10 s ping (after gaps are cut out)
    lat: np.ndarray
    lon: np.ndarray


@dataclass
class DayPlan:
    service_date: date
    trips: list[TripPlan]               # running trips only (ghosts are not here)
    duplicate_prob: np.ndarray          # per minute of the IST day: probability of serving the previous snapshot
    lag_s: np.ndarray                   # per minute of the IST day: feed lag
    truth: pd.DataFrame                 # trip_id, vehicle_id, stop_id, stop_sequence, true_arrival_ts
    ghost_trip_ids: set[str] = field(default_factory=set)            # cancelled trips
    outages: list[tuple[str, int, int]] = field(default_factory=list)  # route blackouts: route_id, start, end
    first_ts: np.ndarray = field(default_factory=lambda: np.zeros(0, np.int64))  # per trip, for snapshot()
    last_ts: np.ndarray = field(default_factory=lambda: np.zeros(0, np.int64))


def _service_window() -> tuple[int, int]:
    return hhmm_to_s(settings.SIM_SERVICE_START), hhmm_to_s(settings.SIM_SERVICE_END)


def _hms(s: np.ndarray) -> list[str]:
    s = np.asarray(s, np.int64)
    return [f"{h:02d}:{m:02d}:{x:02d}" for h, m, x in zip(s // 3600, s // 60 % 60, s % 60, strict=True)]


def _walk(rng: np.random.Generator, n: int) -> np.ndarray:
    """n stop positions (local metres) with SPACING_M steps and ±TURN_DEG turns, kept inside the city box."""
    lat0, lon0, lat1, lon1 = settings.CITY_BBOX
    (x0, x1), (y0, y1) = (geo.to_xy([lat0, lat1], [lon0, lon1])[i] for i in (0, 1))
    m = 1000.0  # margin so jittered shape points stay inside too
    p = rng.uniform(-8000, 8000, 2)
    heading = rng.uniform(0, 2 * np.pi)
    pts = [p]
    while len(pts) < n:
        step, turn = rng.uniform(*SPACING_M), np.radians(rng.uniform(-TURN_DEG, TURN_DEG))
        q = p + step * np.array([np.cos(heading + turn), np.sin(heading + turn)])
        if not (x0 + m < q[0] < x1 - m and y0 + m < q[1] < y1 - m):
            heading = np.arctan2(-p[1], -p[0])  # head back towards the centre and retry
            continue
        heading += turn
        pts.append(p := q)
    return np.array(pts)


def build_network(seed: int) -> Network:
    """SIMULATOR.md §1-2. Deterministic from `seed`."""
    rng = np.random.default_rng(seed)
    start_s, end_s = _service_window()
    v_sched = SCHEDULE_SPEED_KMH / 3.6
    names = rng.choice(np.arange(100, 1000), settings.SIM_ROUTES, replace=False)
    # own stream so the main draws (and the stored history) stay unchanged; without replacement ->
    # each route's two endpoints differ and every long name is unique
    ends = np.random.default_rng([seed, 1]).choice(LOCALITIES, (settings.SIM_ROUTES, 2), replace=False)
    routes, stops, trips, stop_times, shapes = [], [], [], [], []
    profiles, headways, speeds = {}, {}, {}
    for r in range(settings.SIM_ROUTES):
        rid = f"R{r + 1:02d}"
        profile = ("good", "fair", "poor")[r % 3]
        n = int(rng.integers(STOPS_RANGE[0], STOPS_RANGE[1] + 1))
        xy = _walk(rng, n)
        mid = (xy[:-1] + xy[1:]) / 2 + rng.uniform(-SHAPE_JITTER_M, SHAPE_JITTER_M, (n - 1, 2))
        shape_xy = np.empty((2 * n - 1, 2))
        shape_xy[0::2], shape_xy[1::2] = xy, mid
        lat, lon = geo.to_latlon(xy[:, 0], xy[:, 1])
        slat, slon = geo.to_latlon(shape_xy[:, 0], shape_xy[:, 1])
        loc = rng.choice(LOCALITIES, n)
        loc[0], loc[-1] = ends[r]
        kind = rng.choice(STOP_TYPES, n)
        stop_ids = [f"S{r + 1:02d}{i + 1:02d}" for i in range(n)]
        stops += [dict(stop_id=s, stop_name=f"{a} {b}", stop_lat=round(float(la), 6), stop_lon=round(float(lo), 6))
                  for s, a, b, la, lo in zip(stop_ids, loc, kind, lat, lon, strict=True)]
        shapes += [dict(shape_id=f"SH{rid}", shape_pt_sequence=i + 1, shape_pt_lat=round(float(la), 6),
                        shape_pt_lon=round(float(lo), 6)) for i, (la, lo) in enumerate(zip(slat, slon, strict=True))]
        routes.append(dict(route_id=rid, agency_id="SIM", route_short_name=str(names[r]),
                           route_long_name=f"{loc[0]} to {loc[-1]}", route_type=3))
        profiles[rid] = profile
        headways[rid] = int(rng.choice(WEEKDAY_HEADWAYS_MIN))
        speeds[rid] = float(rng.uniform(*PROFILES[profile]["speed_kmh"]))
        seg = np.linalg.norm(np.diff(shape_xy, axis=0), axis=1)
        offs = np.round(np.concatenate([[0.0], np.cumsum(seg)])[0::2] / v_sched).astype(np.int64)
        for sid, hw_s in (("WK", headways[rid] * 60), ("WE", int(headways[rid] * 60 * WEEKEND_HEADWAY_X))):
            for dep in range(start_s, end_s - int(offs[-1]) + 1, hw_s):  # trips end within the service window
                tid = f"{rid}_{sid}_{dep // 3600:02d}{dep // 60 % 60:02d}"
                trips.append(dict(route_id=rid, service_id=sid, trip_id=tid, shape_id=f"SH{rid}", direction_id=0))
                hms = _hms(dep + offs)
                stop_times += [dict(trip_id=tid, arrival_time=h, departure_time=h, stop_id=s, stop_sequence=i + 1)
                               for i, (h, s) in enumerate(zip(hms, stop_ids, strict=True))]
    calendar = pd.DataFrame([
        dict(service_id="WK", monday=1, tuesday=1, wednesday=1, thursday=1, friday=1, saturday=0, sunday=0,
             start_date="20250101", end_date="20301231"),
        dict(service_id="WE", monday=0, tuesday=0, wednesday=0, thursday=0, friday=0, saturday=1, sunday=1,
             start_date="20250101", end_date="20301231")])
    return Network(pd.DataFrame(routes), pd.DataFrame(stops), pd.DataFrame(trips), pd.DataFrame(stop_times),
                   pd.DataFrame(shapes), calendar, profiles, headways, speeds)


def write_gtfs(net: Network, out_dir: Path) -> Path:
    """Write agency/routes/stops/trips/stop_times/shapes/calendar .txt files and a zip. Returns the zip path."""
    out_dir = Path(out_dir)
    txt_dir = out_dir / "gtfs_static"
    txt_dir.mkdir(parents=True, exist_ok=True)
    agency = pd.DataFrame([dict(agency_id="SIM", agency_name="BusTruth Simulated Transit",
                                agency_url="https://example.invalid", agency_timezone=settings.CITY_TZ)])
    tables = dict(agency=agency, routes=net.routes, stops=net.stops, trips=net.trips, stop_times=net.stop_times,
                  shapes=net.shapes, calendar=net.calendar)
    zip_path = out_dir / "gtfs_static.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, df in tables.items():
            df.to_csv(txt_dir / f"{name}.txt", index=False)
            zf.write(txt_dir / f"{name}.txt", f"{name}.txt")
    return zip_path


def build_day_plan(net: Network, d: date, seed: int) -> DayPlan:
    """SIMULATOR.md §3-4 for one service date. rng = default_rng([seed, yyyymmdd])."""
    rng = np.random.default_rng([seed, d.year * 10000 + d.month * 100 + d.day])
    start_s, end_s = _service_window()
    midnight = ts_at(d, 0)
    service_id = "WE" if d.weekday() >= 5 else "WK"

    # feed-level faults, per minute of the day
    dup = np.full(1440, DUP_PROB)
    bad_hour = int(rng.integers(start_s // 3600, max(start_s // 3600 + 1, end_s // 3600)))
    dup[bad_hour * 60:(bad_hour + 1) * 60] = DUP_PROB_BAD_HOUR
    lag = rng.integers(LAG_S[0], LAG_S[1] + 1, 1440)
    lag_start = int(rng.integers(start_s // 60, max(start_s // 60 + 1, end_s // 60 - LAG_BAD_MIN)))
    # one constant lag for the whole stretch: header timestamps then never repeat between 30 s polls
    lag[lag_start:lag_start + LAG_BAD_MIN] = rng.integers(LAG_BAD_S[0], LAG_BAD_S[1] + 1)

    st = net.stop_times.merge(net.trips[["trip_id", "route_id", "service_id"]], on="trip_id")
    st = st[st.service_id == service_id].sort_values(["route_id", "trip_id", "stop_sequence"])
    plans, truth, ghosts, outages = [], [], set(), []
    for r, (rid, g) in enumerate(st.groupby("route_id", sort=True)):
        prof = PROFILES[net.profiles[rid]]
        shp = net.shapes[net.shapes.shape_id == f"SH{rid}"].sort_values("shape_pt_sequence")
        line = geo.shape_line(shp.shape_pt_lat.to_numpy(), shp.shape_pt_lon.to_numpy())
        stop_ids = g[g.trip_id == g.trip_id.iloc[0]].stop_id.to_numpy()
        sx, sy = geo.to_xy(*net.stops.set_index("stop_id").loc[stop_ids, ["stop_lat", "stop_lon"]].to_numpy().T)
        dist = geo.project(line, sx, sy)[0]
        seg_len = np.diff(dist)
        trip_ids = g.trip_id.drop_duplicates().to_numpy()
        sched = np.array([gtfs_time_to_s(x) for x in g.groupby("trip_id").departure_time.first().loc[trip_ids]])
        n, k = len(trip_ids), len(stop_ids)
        hw_s = sched[1] - sched[0] if n > 1 else 600

        start = midnight + sched + rng.normal(0, prof["dispatch_sigma_s"], n)
        start += (rng.random(n) < prof["bunch_share"]) * prof["bunch_shift"] * hw_s
        ghost = rng.random(n) < prof["cancel_share"]
        # route blackouts: the whole route's GPS goes dark; buses still run (truth keeps them), the feed is silent
        (b_lo, b_hi), b_p, b_min = prof["blackouts"]
        n_black = int(rng.integers(b_lo, b_hi + 1)) if rng.random() < b_p else 0
        dark = []
        for _ in range(n_black):
            dur = int(rng.uniform(*b_min) * 60)
            o0 = int(midnight + rng.uniform(start_s, end_s - dur))
            outages.append((rid, o0, o0 + dur))
            dark.append((o0, o0 + dur))

        # true timeline: one trip_factor per trip (correlated segments), noise per segment
        trip_f = rng.lognormal(0, 0.10, n)
        noise = rng.lognormal(0, 0.15, (n, k - 1))
        dwell = rng.uniform(*DWELL_S, (n, k))
        dwell[:, [0, -1]] = 0
        v = net.speed_kmh[rid] / 3.6
        arr = np.empty((n, k))
        dep = np.empty((n, k))
        arr[:, 0] = dep[:, 0] = start
        for j in range(k - 1):  # loop over segments, vectorised over trips
            hf = _HF[hour_of_day_np(dep[:, j].astype(np.int64))]
            arr[:, j + 1] = dep[:, j] + seg_len[j] / v * hf * trip_f * noise[:, j]
            dep[:, j + 1] = arr[:, j + 1] + dwell[:, j + 1]
        arr, dep = np.round(arr).astype(np.int64), np.round(dep).astype(np.int64)

        send = rng.random(n) >= MISSING_TRIP_SHARE
        has_gap = rng.random(n) < prof["ping_gap_chance"]
        gap_len = rng.uniform(*GAP_S, n)
        gap_at = arr[:, 0] + rng.random(n) * np.maximum(arr[:, -1] - arr[:, 0] - gap_len, 0)

        # vehicles: FIFO pool (round-robin), a new vehicle only when none is free
        run = np.flatnonzero(~ghost)
        ghosts |= set(trip_ids[ghost])
        vehicle: dict[int, int] = {}
        free: list[tuple[int, int]] = []
        n_veh = 0
        for i in run[np.argsort(arr[run, 0], kind="stable")]:
            if free and free[0][0] <= arr[i, 0]:
                vk = heapq.heappop(free)[1]
            else:
                vk, n_veh = n_veh, n_veh + 1
            vehicle[i] = vk
            heapq.heappush(free, (int(arr[i, -1]) + LAYOVER_S, vk))

        # pings every SIM_PING_EVERY_S along the shape; one shapely call per route
        ts_list, d_list = [], []
        for i in run:
            knots_t = np.column_stack([arr[i], dep[i]]).ravel()[:-1]   # arr0, dep0, arr1, dep1, ..., arr_last
            knots_d = np.repeat(dist, 2)[:-1]
            t = np.arange(arr[i, 0], arr[i, -1] + 1, settings.SIM_PING_EVERY_S, dtype=np.int64)
            if has_gap[i]:
                t = t[(t < gap_at[i]) | (t >= gap_at[i] + gap_len[i])]
            for o0, o1 in dark:
                t = t[(t < o0) | (t >= o1)]
            ts_list.append(t)
            d_list.append(np.interp(t, knots_t, knots_d))
        x, y = geo.point_at(line, np.concatenate(d_list))
        x = x + rng.normal(0, settings.SIM_GPS_NOISE_M, len(x))
        y = y + rng.normal(0, settings.SIM_GPS_NOISE_M, len(y))
        lat, lon = geo.to_latlon(x, y)
        cuts = np.cumsum([len(t) for t in ts_list])[:-1]
        for i, t, la, lo in zip(run, ts_list, np.split(lat, cuts), np.split(lon, cuts), strict=True):
            vid = f"DL1PC{1000 + 100 * r + vehicle[i]:04d}"
            if len(t):  # a trip entirely inside a blackout never reaches the feed
                plans.append(TripPlan(trip_ids[i], rid, vid, bool(send[i]), t, la, lo))
            truth.append(pd.DataFrame(dict(trip_id=trip_ids[i], vehicle_id=vid, stop_id=stop_ids,
                                           stop_sequence=np.arange(1, k + 1), true_arrival_ts=arr[i])))
    return DayPlan(d, plans, dup, lag, pd.concat(truth, ignore_index=True), ghosts, outages,
                   np.array([p.t[0] for p in plans], np.int64), np.array([p.t[-1] for p in plans], np.int64))


def snapshot(plan: DayPlan, at_ts: int, rng: np.random.Generator) -> bytes:
    """Serialised FeedMessage (VehiclePositions) as the feed would look at `at_ts`, with faults applied."""
    minute = int(np.clip((at_ts - ts_at(plan.service_date, 0)) // 60, 0, 1439))
    feed_ts = int(at_ts - plan.lag_s[minute])
    every = settings.SIM_PING_EVERY_S
    active = np.flatnonzero((plan.first_ts <= feed_ts) & (plan.last_ts > feed_ts - every))
    stale = rng.random(len(active)) < STALE_SHARE
    back = rng.integers(STALE_BACK_S[0], STALE_BACK_S[1] + 1, len(active))
    invalid = rng.random(len(active)) < INVALID_SHARE

    feed = gtfs_realtime_pb2.FeedMessage()
    feed.header.gtfs_realtime_version = "2.0"
    feed.header.incrementality = gtfs_realtime_pb2.FeedHeader.FULL_DATASET
    feed.header.timestamp = feed_ts
    for j, i in enumerate(active):
        tp = plan.trips[i]
        k = int(np.searchsorted(tp.t, feed_ts - back[j] if stale[j] else feed_ts, side="right")) - 1
        if k < 0 or (not stale[j] and tp.t[k] <= feed_ts - every):
            continue  # inside this trip's ping gap: the vehicle is silent
        e = feed.entity.add()
        e.id = tp.vehicle_id
        v = e.vehicle
        v.trip.trip_id = tp.trip_id if tp.send_trip_id else ""
        v.trip.route_id = tp.route_id
        v.vehicle.id = v.vehicle.label = tp.vehicle_id
        v.position.latitude = 0.0 if invalid[j] else float(tp.lat[k])
        v.position.longitude = 0.0 if invalid[j] else float(tp.lon[k])
        v.timestamp = int(tp.t[k])
    return feed.SerializeToString()


class SimFeedSource:
    """FeedSource backed by the simulator. Used in-process by backfill and by the HTTP server."""

    source = "sim"

    def __init__(self, net: Network, seed: int, truth_dir: Path | None = None):
        self.net = net
        self.seed = seed
        self.truth_dir = truth_dir          # where <date>.csv ground truth goes; None = don't write
        self._plan_cache: tuple[date, DayPlan] | None = None
        self._last: bytes | None = None
        self._lock = threading.Lock()

    def plan(self, d: date) -> DayPlan:
        """The day's plan, built lazily and cached (one day at a time)."""
        if self._plan_cache is None or self._plan_cache[0] != d:
            p = build_day_plan(self.net, d, self.seed)
            if self.truth_dir is not None:
                self.truth_dir.mkdir(parents=True, exist_ok=True)
                p.truth.to_csv(self.truth_dir / f"{d.isoformat()}.csv", index=False)
            self._plan_cache = (d, p)
        return self._plan_cache[1]

    def poll_times(self, d: date) -> list[int]:
        """Unix seconds every POLL_INTERVAL_S across the service day `d`."""
        start_s, end_s = _service_window()
        return list(range(ts_at(d, start_s), ts_at(d, end_s), settings.POLL_INTERVAL_S))

    def fetch(self, at_ts: int | None = None) -> FetchResult:
        """at_ts=None means wall-clock now. Duplicate snapshots return the previous bytes exactly."""
        at = int(time.time()) if at_ts is None else int(at_ts)
        with self._lock:
            plan = self.plan(service_date(at))
            rng = np.random.default_rng([self.seed, at])
            minute = int(np.clip((at - ts_at(plan.service_date, 0)) // 60, 0, 1439))
            if rng.random() < plan.duplicate_prob[minute] and self._last is not None:
                content = self._last
            else:
                content = snapshot(plan, at, rng)
            self._last = content
            latency = int(rng.integers(LATENCY_MS[0], LATENCY_MS[1] + 1))
        return FetchResult(content, 200, latency, at, self.source)


def serve(port: int) -> None:
    """HTTP: /api/realtime/VehiclePositions.pb, /gtfs/static.zip, /health (SIMULATOR.md §5)."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    net = build_network(settings.SIM_SEED)
    data = Path(settings.DATA_DIR)
    zip_bytes = write_gtfs(net, data).read_bytes()
    src = SimFeedSource(net, settings.SIM_SEED, truth_dir=data / "sim_truth")

    class Handler(BaseHTTPRequestHandler):
        def _send(self, status: int, body: bytes, ctype: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            path = self.path.split("?")[0]
            if path == "/api/realtime/VehiclePositions.pb":
                r = src.fetch()
                time.sleep(r.latency_ms / 1000)
                self._send(200, r.content, "application/x-protobuf")
            elif path == "/gtfs/static.zip":
                self._send(200, zip_bytes, "application/zip")
            elif path == "/health":
                now = int(time.time())
                feed = gtfs_realtime_pb2.FeedMessage()
                feed.ParseFromString(snapshot(src.plan(service_date(now)), now, np.random.default_rng(0)))
                body = dict(ok=True, service_date=service_date(now).isoformat(), active_vehicles=len(feed.entity))
                self._send(200, json.dumps(body).encode(), "application/json")
            else:
                self._send(404, b'{"error": "not found"}', "application/json")

        def log_message(self, fmt: str, *args) -> None:  # keep the key out of logs
            pass

    print(f"sim listening on :{port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()


def backfill(days: int) -> None:
    """Previous `days` dates through poller.ingest_fetch in-process; sets meta (SIMULATOR.md §5)."""
    from worker import db, poller
    from worker.timeutil import previous_dates

    seed = settings.SIM_SEED
    src = SimFeedSource(build_network(seed), seed, truth_dir=Path(settings.DATA_DIR) / "sim_truth")
    state = poller.PollerState()
    today = service_date(int(time.time()))
    dates = previous_dates(today, days)
    with db.connect() as conn:
        for d in dates:
            t0 = time.time()
            rows = [poller.ingest_fetch(conn, src, state, at) for at in src.poll_times(d)]
            print(f"backfill {d}: {len(rows)} fetches, {sum(r['n_kept'] - r['n_dup_ping'] for r in rows)} pings "
                  f"stored ({time.time() - t0:.0f} s)", flush=True)
        for k, v in dict(data_mode="simulated", sim_seed=seed, first_service_date=dates[0].isoformat(),
                         holdout_date=dates[-1].isoformat(), city_name=settings.CITY_NAME).items():
            db.set_meta(conn, k, v)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="worker.simulate")
    sub = p.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("gtfs")
    g.add_argument("--out", default="data")
    s = sub.add_parser("serve")
    s.add_argument("--port", type=int, default=8090)
    b = sub.add_parser("backfill")
    b.add_argument("--days", type=int, default=None)
    args = p.parse_args(argv)

    if args.cmd == "gtfs":
        print(write_gtfs(build_network(settings.SIM_SEED), Path(args.out)))
    elif args.cmd == "serve":
        serve(args.port)
    elif args.cmd == "backfill":
        backfill(args.days or settings.SIM_BACKFILL_DAYS)


if __name__ == "__main__":
    main()
