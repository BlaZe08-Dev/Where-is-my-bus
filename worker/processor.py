"""Pings -> trip_pings -> stop_passages -> headways, then metrics + segment builders. METHODOLOGY §2 (step 4).

    python -m worker.processor          # run_all once
"""
from __future__ import annotations

import time

import numpy as np
import pandas as pd
import psycopg

from worker import geo
from worker.config import settings
from worker.db import copy_rows, read_df, set_meta, truncate
from worker.timeutil import day_type, hour_of_day_np, ist_iso, service_date_np

_BIG_M = 1e7  # metres: offsets each trip's distances so one global array stays sorted across trips


def interpolate_passages(t: np.ndarray, d: np.ndarray, stop_d: np.ndarray, max_gap_s: int
                         ) -> tuple[np.ndarray, np.ndarray]:
    """Pure function (METHODOLOGY §2.4). t: int64 ping times sorted; d: monotone distances; stop_d: stop distances.
    Returns (passed_at float array with NaN where skipped, gap_s array: >0 where skipped for a gap, else 0).
    Uses np.searchsorted(d, stop_d, 'left'); i == 0 or i == len(d) -> NaN (not observed)."""
    t = np.asarray(t, float)
    d = np.asarray(d, float)
    stop_d = np.asarray(stop_d, float)
    nan = np.full(stop_d.shape, np.nan)
    if len(d) < 2:
        return nan, np.zeros(stop_d.shape, np.int64)
    i = np.searchsorted(d, stop_d, "left")
    seen = (i > 0) & (i < len(d))
    j = np.clip(i, 1, len(d) - 1)
    t0, t1, d0, d1 = t[j - 1], t[j], d[j - 1], d[j]
    dd = d1 - d0
    frac = np.divide(stop_d - d0, dd, out=np.zeros_like(dd), where=dd > 0)  # d[i] == d[i-1] -> t[i-1]
    gap = t1 - t0
    is_gap = seen & (gap > max_gap_s)
    passed = np.where(seen & ~is_gap, t0 + frac * gap, nan)
    return passed, np.where(is_gap, np.round(gap), 0).astype(np.int64)


def make_trip_keys(trip_id: np.ndarray, route_id: np.ndarray, vehicle_id: np.ndarray, t: np.ndarray,
                   raw_dist: np.ndarray, shape_len: np.ndarray) -> np.ndarray:
    """METHODOLOGY §2.3 fallback keys 'route:vehicle:run' for rows with NULL trip_id.
    run (from 0) increments per (route, vehicle) when raw distance drops > 50% of the shape or the gap > 20 min.
    Rows with neither id get None."""
    trip_id = np.asarray(trip_id, dtype=object)
    route_id = np.asarray(route_id, dtype=object)
    keys = trip_id.copy()
    idx = np.flatnonzero(pd.isna(trip_id) & pd.notna(route_id))
    keys[pd.isna(trip_id)] = None
    if idx.size == 0:
        return keys
    r = route_id[idx].astype(str)
    v = np.asarray(vehicle_id, dtype=object)[idx].astype(str)
    tt = np.asarray(t, np.int64)[idx]
    order = np.lexsort((tt, v, r))
    r, v, tt = r[order], v[order], tt[order]
    dd = np.asarray(raw_dist, float)[idx][order]
    ln = np.asarray(shape_len, float)[idx][order]
    same = np.r_[False, (r[1:] == r[:-1]) & (v[1:] == v[:-1])]
    brk = same & np.r_[False, (dd[:-1] - dd[1:] > 0.5 * ln[1:]) | (np.diff(tt) > settings.RUN_SPLIT_GAP_S)]
    cs = np.cumsum(brk)
    start = np.maximum.accumulate(np.where(same, 0, np.arange(len(r))))
    run = cs - cs[start]
    keys[idx[order]] = [f"{a}:{b}:{c}" for a, b, c in zip(r, v, run, strict=True)]
    return keys


def _stage(conn: psycopg.Connection, name: str, cols: str, columns: list[str], rows) -> None:
    """Temp table + COPY, the poller's pattern; the caller INSERTs ... SELECT with to_timestamp()."""
    with conn.cursor() as cur:
        cur.execute(f"DROP TABLE IF EXISTS {name}")
        cur.execute(f"CREATE TEMP TABLE {name} ({cols}) ON COMMIT DROP")
    copy_rows(conn, name, columns, rows)


def build_trip_pings(conn: psycopg.Connection) -> int:
    """raw_pings -> trip_pings (snap via geo.project, drop off-route, monotone dist). Returns rows written.
    A trip instance is one trip_key split on gaps > RUN_SPLIT_GAP_S (GTFS trip_ids repeat every day);
    its service_date is the IST date of its first ping and dist_m is monotone within it."""
    shapes = read_df(conn, "SELECT s.route_id, s.length_m, p.shape_pt_lat AS lat, p.shape_pt_lon AS lon "
                           "FROM route_shapes s JOIN gtfs_shapes p USING (shape_id) "
                           "ORDER BY s.route_id, p.shape_pt_sequence")
    truncate(conn, "trip_pings")
    n = 0
    for rid, s in shapes.groupby("route_id", sort=False):  # one route at a time: keys never cross routes, and memory stays small
        n += _route_trip_pings(conn, rid, s)
    conn.commit()
    return n


def _route_trip_pings(conn: psycopg.Connection, rid: str, s: pd.DataFrame) -> int:
    g = read_df(conn, """
        SELECT EXTRACT(EPOCH FROM p.ping_ts)::bigint AS t, p.vehicle_id, p.trip_id,
               COALESCE(p.route_id, gt.route_id) AS route_id, p.lat, p.lon
        FROM raw_pings p LEFT JOIN gtfs_trips gt ON gt.trip_id = p.trip_id
        WHERE p.ping_ts IS NOT NULL AND p.vehicle_id IS NOT NULL AND COALESCE(p.route_id, gt.route_id) = %s""", (rid,))
    if g.empty:
        return 0
    line = geo.shape_line(s.lat.to_numpy(), s.lon.to_numpy())
    dist, off = geo.project(line, *geo.to_xy(g.lat.to_numpy(), g.lon.to_numpy()))
    p = g.assign(dist=dist, off=off, shape_len=float(s.length_m.iloc[0]))
    p = p[p.off <= settings.OFFROUTE_M].reset_index(drop=True)
    if p.empty:
        return 0
    p["key"] = make_trip_keys(p.trip_id.to_numpy(), p.route_id.to_numpy(), p.vehicle_id.to_numpy(),
                              p.t.to_numpy(), p.dist.to_numpy(), p.shape_len.to_numpy())
    p = p[p.key.notna()].sort_values(["key", "t"]).drop_duplicates(["key", "t"])
    key, t = p.key.to_numpy(), p.t.to_numpy(np.int64)
    new = np.r_[True, (key[1:] != key[:-1]) | (np.diff(t) > settings.RUN_SPLIT_GAP_S)]
    inst = np.cumsum(new)
    first_t = t[np.flatnonzero(new)][inst - 1]
    mono = np.maximum.accumulate(p.dist.to_numpy() + inst * _BIG_M) - inst * _BIG_M
    _stage(conn, "stage_tp", "trip_key TEXT, route_id TEXT, vehicle_id TEXT, t BIGINT, dist_m FLOAT8, "
                             "offroute_m FLOAT8, service_date DATE",
           ["trip_key", "route_id", "vehicle_id", "t", "dist_m", "offroute_m", "service_date"],
           zip(key, p.route_id, p.vehicle_id, t.tolist(), mono.tolist(), p.off.tolist(),
               service_date_np(first_t).tolist(), strict=True))
    with conn.cursor() as cur:
        cur.execute("INSERT INTO trip_pings (trip_key, route_id, vehicle_id, ping_ts, dist_m, offroute_m, "
                    "service_date) SELECT trip_key, route_id, vehicle_id, to_timestamp(t), dist_m, offroute_m, "
                    "service_date FROM stage_tp")
        n = cur.rowcount
        cur.execute("DROP TABLE stage_tp")
    return n


def build_stop_passages(conn: psycopg.Connection) -> int:
    """trip_pings + route_stops -> stop_passages (method='interpolated') and passage_gaps.
    Vectorised over all trips: each (trip_key, service_date) gets a distance offset of k * _BIG_M so one
    searchsorted covers every trip; brackets that cross a trip boundary are masked out."""
    rs = read_df(conn, "SELECT route_id, stop_sequence, stop_id, dist_m FROM route_stops "
                       "ORDER BY route_id, stop_sequence")
    truncate(conn, "stop_passages", "passage_gaps")
    n = 0
    for rid, r in rs.groupby("route_id", sort=False):  # one route at a time keeps memory small (Render 512 MB)
        n += _route_passages(conn, rid, r)
    conn.commit()
    return n


def _route_passages(conn: psycopg.Connection, rid: str, rs: pd.DataFrame) -> int:
    tp = read_df(conn, "SELECT trip_key, service_date, route_id, vehicle_id, EXTRACT(EPOCH FROM ping_ts)::bigint "
                       "AS t, dist_m FROM trip_pings WHERE route_id = %s ORDER BY trip_key, service_date, ping_ts",
                 (rid,))
    if tp.empty:
        return 0
    new = (tp.trip_key != tp.trip_key.shift()) | (tp.service_date != tp.service_date.shift())
    k = np.cumsum(new.to_numpy()) - 1                       # trip index per ping
    starts = np.flatnonzero(new.to_numpy())
    ends = np.r_[starts[1:], len(tp)]
    D = np.maximum.accumulate(tp.dist_m.to_numpy() + k * _BIG_M)
    trips = tp.iloc[starts][["trip_key", "service_date", "route_id", "vehicle_id"]].reset_index(drop=True)
    trips["k"] = np.arange(len(trips))
    st = trips.merge(rs, on="route_id")                     # one row per (trip, stop)
    S = st.dist_m.to_numpy() + st.k.to_numpy() * _BIG_M
    i = np.searchsorted(D, S, "left")
    inside = (i > starts[st.k]) & (i < ends[st.k])
    passed, gap = interpolate_passages(tp.t.to_numpy(), D, S, settings.PASSAGE_MAX_GAP_S)
    ok = inside & ~np.isnan(passed)
    sp = st[ok].assign(t=passed[ok])
    sp_ts = np.floor(sp.t.to_numpy()).astype(np.int64)
    sd = sp.service_date.to_numpy()
    _stage(conn, "stage_sp", "trip_id TEXT, vehicle_id TEXT, stop_id TEXT, route_id TEXT, t FLOAT8, seq INT, "
                             "service_date DATE, hour INT, day_type TEXT",
           ["trip_id", "vehicle_id", "stop_id", "route_id", "t", "seq", "service_date", "hour", "day_type"],
           zip(sp.trip_key, sp.vehicle_id, sp.stop_id, sp.route_id, sp.t.tolist(), sp.stop_sequence.tolist(),
               sd, hour_of_day_np(sp_ts).tolist(), [day_type(x) for x in sd], strict=True))
    g = st[inside & (gap > 0)]
    copy_rows(conn, "passage_gaps", ["trip_id", "service_date", "route_id", "stop_id", "stop_sequence", "gap_s"],
              zip(g.trip_key, g.service_date, g.route_id, g.stop_id, g.stop_sequence.tolist(),
                  gap[inside & (gap > 0)].tolist(), strict=True))
    with conn.cursor() as cur:
        cur.execute("""INSERT INTO stop_passages (trip_id, vehicle_id, stop_id, route_id, passed_at, method,
                         stop_sequence, service_date, hour_of_day, day_type)
                       SELECT trip_id, vehicle_id, stop_id, route_id, to_timestamp(t), 'interpolated', seq,
                              service_date, hour, day_type FROM stage_sp""")
        n = cur.rowcount
        cur.execute("DROP TABLE stage_sp")
    return n


def build_headways(conn: psycopg.Connection) -> int:
    """stop_passages -> headways per (route, stop, service_date); drop < MIN_HEADWAY_S."""
    truncate(conn, "headways")
    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO headways (route_id, stop_id, passed_at, headway_s, service_date, hour_of_day, day_type)
            SELECT route_id, stop_id, passed_at, round(h)::int, service_date, hour_of_day, day_type FROM (
              SELECT *, EXTRACT(EPOCH FROM passed_at - lag(passed_at) OVER (
                       PARTITION BY route_id, stop_id, service_date ORDER BY passed_at)) AS h
              FROM stop_passages) x
            WHERE h >= %s
            ON CONFLICT DO NOTHING""", (settings.MIN_HEADWAY_S,))
        n = cur.rowcount
    conn.commit()
    return n


def run_all(conn: psycopg.Connection) -> dict[str, float]:
    """The fixed order from ARCHITECTURE §3. Sets meta.built_at at the end. Returns timings per stage."""
    from worker import eta, metrics  # imported here to avoid cycles

    stages = [build_trip_pings, build_stop_passages, build_headways, metrics.build_ghost_windows,
              metrics.build_route_metrics, metrics.build_route_summary, metrics.build_feed_hourly,
              eta.build_segment_obs, eta.build_segment_times]
    timings: dict[str, float] = {}
    for fn in stages:
        t0 = time.time()
        try:
            fn(conn)
        except Exception:
            conn.rollback()
            raise
        timings[fn.__name__] = round(time.time() - t0, 2)
    set_meta(conn, "built_at", ist_iso(time.time()))
    timings["total"] = round(sum(timings.values()), 2)
    return timings


if __name__ == "__main__":
    from worker.db import connect
    with connect() as c:
        print(run_all(c))
