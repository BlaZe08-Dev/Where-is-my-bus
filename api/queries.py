"""SQL per endpoint (step 6). One function per endpoint, each taking a connection. Shapes: docs/API.md."""
from __future__ import annotations

import threading
import time

import psycopg
from psycopg.rows import dict_row

from api.deps import cache
from worker import geo
from worker.config import settings
from worker.db import read_df
from worker.metrics import label
from worker.timeutil import ist_iso

# (ok_max, warn_max): value <= ok_max -> ok, <= warn_max -> warn, else bad. Must match API.md threshold_text.
HEALTH_THRESHOLDS: dict[str, tuple[float, float]] = {
    "freshness": (30.0, 90.0),
    "duplicate_ratio": (0.02, 0.10),
    "ping_gap_p90": (45.0, 120.0),
    "missing_trip_rate": (0.02, 0.10),
    "stale_share": (0.02, 0.10),
    "invalid_share": (0.01, 0.05),
}


def _now() -> int:
    """Wall clock in both modes (api/CLAUDE.md). Tests monkeypatch this to sit inside the fixture's day."""
    return int(time.time())


def health_status(key: str, value: float | None) -> str:
    if value is None:
        return "warn"
    ok, warn = HEALTH_THRESHOLDS[key]
    return "ok" if value <= ok else "warn" if value <= warn else "bad"


def meta(conn: psycopg.Connection) -> dict:
    """/api/meta. Works on an empty DB (defaults), so the app is runnable from step 1."""
    with conn.cursor() as cur:
        cur.execute("SELECT key, value FROM meta")
        m = dict(cur.fetchall())
        cur.execute("SELECT count(*) FROM gtfs_routes")
        n_routes = cur.fetchone()[0]
    mode = m.get("data_mode", settings.DATA_MODE)
    return {
        "data_mode": mode,
        "feed_source": "otd" if mode == "live" else "sim",
        "city_name": m.get("city_name", settings.CITY_NAME),
        "now": ist_iso(_now()),
        "first_service_date": m.get("first_service_date"),
        "holdout_date": m.get("holdout_date"),
        "n_routes": n_routes,
        "built_at": m.get("built_at"),
        "map_center": list(settings.CITY_CENTER),
    }




# ---------------------------------------------------------------- routes

_SCORE_SQL = """
    SELECT r.route_id, COALESCE(r.route_short_name, '') AS short_name, COALESCE(r.route_long_name, '') AS long_name,
           s.reliability_index, s.ewt_s, s.ghost_rate, s.ping_gap_p90_s, s.bunching_share, s.sched_headway_s,
           s.mean_headway_s, COALESCE(s.n_headways, 0) AS n_headways, COALESCE(s.n_passages, 0) AS n_passages,
           COALESCE(s.n_days, 0) AS n_days, EXTRACT(EPOCH FROM s.last_updated) AS last_updated
    FROM gtfs_routes r LEFT JOIN route_summary s USING (route_id)"""


def _score(row: dict) -> dict:
    ri = row["reliability_index"]
    return row | {
        "reliability_index": None if ri is None else round(ri, 1),
        "label": label(ri),
        "low_sample": row["n_headways"] < settings.MIN_SCORE_HEADWAYS,
        "last_updated": ist_iso(row["last_updated"]),
    }


def routes(conn, sort: str, order: str, min_samples: int) -> dict:
    with conn.cursor(row_factory=dict_row) as cur:
        rows = [_score(r) for r in cur.execute(_SCORE_SQL).fetchall() if r["n_headways"] >= min_samples]
    present = [r for r in rows if r[sort] is not None]
    present.sort(key=lambda r: r[sort], reverse=order == "desc")
    return {"generated_at": ist_iso(_now()), "routes": present + [r for r in rows if r[sort] is None]}  # nulls last


def summary_text(s: dict) -> list[str]:
    """FRONTEND.md §Copy rules, in table order."""
    out = []
    if (s["bunching_share"] or 0) >= 0.15:
        out.append(f"Buses on this route often arrive in bunches: {round(s['bunching_share'] * 100)}% of gaps "
                   "are under half the timetable spacing.")
    if s["ewt_s"] is not None:
        out.append(f"Riders wait about {round(s['ewt_s'] / 60)} min longer than the timetable spacing implies."
                   if s["ewt_s"] >= 60 else "Waits are close to what the timetable spacing implies.")
    if (s["ghost_rate"] or 0) >= 0.05:
        out.append(f"In {round(s['ghost_rate'] * 100)}% of 15-minute windows no bus was visible at all.")
    if (s["ping_gap_p90_s"] or 0) >= 90:
        out.append("Bus positions often go silent for over a minute, so live times here are less certain.")
    if s["low_sample"]:
        out.append(f"Based on only {s['n_headways']} gaps between buses. Treat this score with caution.")
    return out


def _live_pings(conn, route_ids: list[str], now: int):
    """Latest raw ping per vehicle on these routes within ETA_MAX_VEHICLE_AGE_S before now (ARCHITECTURE §5)."""
    # shortcut: filters on raw_pings.route_id (index); pings with only a trip_id are missed. Upgrade if live OTD drops route_id.
    return read_df(conn, """
        SELECT DISTINCT ON (vehicle_id) vehicle_id, route_id, trip_id, lat, lon,
               EXTRACT(EPOCH FROM ping_ts)::bigint AS ping_ts
        FROM raw_pings
        WHERE route_id = ANY(%(r)s) AND vehicle_id IS NOT NULL
          AND ping_ts > to_timestamp(%(lo)s) AND ping_ts <= to_timestamp(%(now)s)
        ORDER BY vehicle_id, ping_ts DESC""",
                   {"r": route_ids, "lo": now - settings.ETA_MAX_VEHICLE_AGE_S, "now": now})


def route_detail(conn, route_id: str) -> dict | None:
    score = next((r for r in routes(conn, "route_id", "asc", 0)["routes"] if r["route_id"] == route_id), None)
    if score is None:
        return None
    now = _now()
    with conn.cursor(row_factory=dict_row) as cur:
        shape = cur.execute("SELECT ST_AsGeoJSON(geom)::json AS g FROM route_shapes WHERE route_id = %s",
                            (route_id,)).fetchone()
        stops = cur.execute("""
            SELECT rs.stop_id, COALESCE(s.stop_name, rs.stop_id) AS name, rs.stop_sequence AS sequence,
                   s.stop_lat AS lat, s.stop_lon AS lon, rs.dist_m
            FROM route_stops rs JOIN gtfs_stops s USING (stop_id)
            WHERE rs.route_id = %s ORDER BY rs.stop_sequence""", (route_id,)).fetchall()
        hist = {r["b"]: r["n"] for r in cur.execute(
            "SELECT headway_s / 120 AS b, count(*) AS n FROM headways WHERE route_id = %s GROUP BY 1",
            (route_id,)).fetchall()}
    live = _live_pings(conn, [route_id], now)
    vehicles = [{"vehicle_id": v.vehicle_id,
                 "trip_key": v.trip_id if isinstance(v.trip_id, str) and v.trip_id else f"{route_id}:{v.vehicle_id}",
                 "lat": v.lat, "lon": v.lon, "last_ping": ist_iso(v.ping_ts), "last_ping_age_s": int(now - v.ping_ts)}
                for v in live.itertuples()]
    sched = score["sched_headway_s"]
    last = int(3 * sched // 120) if sched else max(hist, default=0)  # last bin is open-ended
    counts = [0] * (last + 1)
    for b, n in hist.items():
        counts[min(int(b), last)] += n
    return {
        "route": score,
        "summary_text": summary_text(score),
        "shape": shape["g"] if shape else {"type": "LineString", "coordinates": []},
        "stops": stops,
        "vehicles": vehicles,
        "headway_histogram": {"bin_width_s": 120, "sched_headway_s": sched,
                              "bins": [{"start_s": i * 120, "count": c} for i, c in enumerate(counts)]},
    }


def route_hourly(conn, route_id: str) -> dict | None:
    """Mean over service days of the same day type; n_headways is the total over those days. Hours 6-21."""
    with conn.cursor(row_factory=dict_row) as cur:
        if cur.execute("SELECT 1 FROM gtfs_routes WHERE route_id = %s", (route_id,)).fetchone() is None:
            return None
        rows = cur.execute("""
            SELECT day_type, hour_of_day AS hour, round(avg(reliability_index)::numeric, 1)::float8 AS reliability_index,
                   avg(ewt_s) AS ewt_s, avg(ghost_rate) AS ghost_rate, avg(ping_gap_p90_s) AS ping_gap_p90_s,
                   COALESCE(sum(n_headways), 0)::int AS n_headways
            FROM route_metrics WHERE route_id = %s AND hour_of_day BETWEEN 6 AND 21
            GROUP BY 1, 2 ORDER BY 1, 2""", (route_id,)).fetchall()
    out = {"weekday": [], "weekend": []}
    for r in rows:
        out[r.pop("day_type")].append(r)
    return {"route_id": route_id, "day_types": out}


# ---------------------------------------------------------------- stops + ETA

_ROUTES_OF_STOP = "ARRAY(SELECT DISTINCT route_id FROM route_stops WHERE stop_id = s.stop_id ORDER BY 1)"


def search_stops(conn, q: str) -> dict:
    pat = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(f"""
            SELECT s.stop_id, s.stop_name AS name, s.stop_lat AS lat, s.stop_lon AS lon, {_ROUTES_OF_STOP} AS routes
            FROM gtfs_stops s WHERE s.stop_name ILIKE %(pat)s OR s.stop_id = %(q)s
            ORDER BY s.stop_id = %(q)s DESC, s.stop_name LIMIT 20""", {"pat": pat, "q": q}).fetchall()
    return {"stops": rows}


def _shape_lines(conn) -> dict:
    lines = cache.get("shape_lines")
    if lines is None:
        sh = read_df(conn, "SELECT s.route_id, p.shape_pt_lat AS lat, p.shape_pt_lon AS lon "
                           "FROM route_shapes s JOIN gtfs_shapes p USING (shape_id) "
                           "ORDER BY s.route_id, p.shape_pt_sequence")
        lines = {r: geo.shape_line(g.lat.to_numpy(), g.lon.to_numpy()) for r, g in sh.groupby("route_id")}
        cache.set("shape_lines", lines)
    return lines


_eta_lock = threading.Lock()  # EtaModel's numpy Generator is not thread-safe


def stop_eta(conn, stop_id: str, eta_model, now: int | None = None) -> dict | None:
    """ARCHITECTURE §5: latest ping per vehicle (<= 5 min old) on each route serving the stop, snapped with
    geo.project, then EtaModel.predict. Upcoming only, p50 <= 60 min, sorted by eta_min, at most 8."""
    now = _now() if now is None else now
    with conn.cursor() as cur:
        name = cur.execute("SELECT stop_name FROM gtfs_stops WHERE stop_id = %s", (stop_id,)).fetchone()
        if name is None:
            return None
        at = cur.execute("""
            SELECT rs.route_id, rs.stop_sequence, rs.dist_m, COALESCE(r.route_short_name, rs.route_id),
                   s.reliability_index
            FROM route_stops rs JOIN gtfs_routes r USING (route_id) LEFT JOIN route_summary s USING (route_id)
            WHERE rs.stop_id = %s""", (stop_id,)).fetchall()
    live = _live_pings(conn, list({a[0] for a in at}), now)
    lines = _shape_lines(conn)
    arrivals = []
    for rid, g in live.groupby("route_id"):
        if rid not in lines:
            continue
        dist, off = geo.project(lines[rid], *geo.to_xy(g.lat.to_numpy(), g.lon.to_numpy()))
        g = g.assign(dist=dist)[off <= settings.OFFROUTE_M]
        for _, seq, stop_d, short, ri in (a for a in at if a[0] == rid):
            for v in g[g.dist < stop_d - settings.PASSED_STOP_M].itertuples():
                with _eta_lock:
                    res = eta_model.predict(rid, int(v.ping_ts), float(v.dist), int(seq), now, ri)
                if res is None or res.p50_s > 3600:
                    continue
                arrivals.append((res.p50_s, {
                    "route_id": rid, "route_short_name": short, "vehicle_id": v.vehicle_id,
                    "eta_min": res.eta_min, "p10_min": res.p10_min, "p90_min": res.p90_min,
                    "confidence": res.confidence, "fallback_level": res.fallback_level,
                    "last_ping_age_s": res.ping_age_s, "text": res.text}))
    arrivals.sort(key=lambda a: (a[1]["eta_min"], a[0]))
    return {"stop_id": stop_id, "stop_name": name[0], "generated_at": ist_iso(now),
            "arrivals": [a for _, a in arrivals[:8]]}


def nearby_stops(conn, lat: float, lon: float, radius_m: int, eta_model) -> dict:
    out = {"center": {"lat": lat, "lon": lon}, "stops": []}
    if not bool(geo.in_bbox(lat, lon)):
        return out
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(f"""
            WITH p AS (SELECT ST_SetSRID(ST_MakePoint(%(lon)s, %(lat)s), 4326)::geography AS g)
            SELECT s.stop_id, s.stop_name AS name, s.stop_lat AS lat, s.stop_lon AS lon,
                   round(ST_Distance(s.geom, p.g))::int AS distance_m, {_ROUTES_OF_STOP} AS routes
            FROM gtfs_stops s, p WHERE ST_DWithin(s.geom, p.g, %(r)s)
            ORDER BY distance_m, s.stop_id LIMIT 15""", {"lat": lat, "lon": lon, "r": radius_m}).fetchall()
    now = _now()
    for r in rows:
        arr = stop_eta(conn, r["stop_id"], eta_model, now)["arrivals"][:2]
        r["next"] = [{k: a[k] for k in ("route_short_name", "eta_min", "p10_min", "p90_min", "confidence")}
                     for a in arr]
    out["stops"] = rows
    return out


# ---------------------------------------------------------------- feed health

_CHECKS = {  # key -> (label, unit, plain text with {v} or {p})
    "freshness": ("Feed freshness", "s", "The feed is usually {v:.0f} seconds behind real time."),
    "duplicate_ratio": ("Duplicate snapshots", "ratio", "{p} of fetches returned the same snapshot as the previous one."),
    "ping_gap_p90": ("Ping gaps (p90)", "s", "9 in 10 gaps between a bus's position updates are under {v:.0f} seconds."),
    "missing_trip_rate": ("Missing trip IDs", "ratio", "{p} of bus positions came without a trip ID."),
    "stale_share": ("Stale positions", "ratio", "{p} of positions were over 2 minutes old when we fetched them."),
    "invalid_share": ("Invalid positions", "ratio",
                      "{p} of positions were unusable (no vehicle ID, or outside the city)."),
}


def _threshold_text(key: str, unit: str) -> str:
    ok, warn = HEALTH_THRESHOLDS[key]
    if unit == "s":
        return f"OK under {ok:g} s, warning under {warn:g} s"
    return f"OK under {round(ok * 100, 2):g}%, warning under {round(warn * 100, 2):g}%"


def feed_health(conn) -> dict:
    """The 24 h before now: checks from feed_fetches + raw_pings (METHODOLOGY §3), series from feed_hourly."""
    now = _now()
    p = {"lo": now - 86400, "now": now, "max_gap": settings.PING_GAP_IGNORE_OVER_S}
    with conn.cursor(row_factory=dict_row) as cur:
        a = cur.execute("""
            SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM fetched_at - feed_ts)::float8)
                     FILTER (WHERE NOT is_duplicate AND feed_ts IS NOT NULL) AS freshness,
                   avg(is_duplicate::int)::float8 AS duplicate_ratio,
                   sum(n_missing_trip)::float8 / NULLIF(sum(n_kept), 0) AS missing_trip_rate,
                   sum(n_stale) FILTER (WHERE NOT is_duplicate)::float8
                     / NULLIF(sum(n_entities) FILTER (WHERE NOT is_duplicate), 0) AS stale_share,
                   sum(n_invalid) FILTER (WHERE NOT is_duplicate)::float8
                     / NULLIF(sum(n_entities) FILTER (WHERE NOT is_duplicate), 0) AS invalid_share,
                   count(*)::int AS n_fetches, count(*) FILTER (WHERE is_duplicate)::int AS n_duplicate_fetches,
                   COALESCE(sum(n_kept), 0)::int AS n_kept, COALESCE(sum(n_stale), 0)::int AS n_stale,
                   COALESCE(sum(n_invalid), 0)::int AS n_invalid, COALESCE(sum(n_dup_ping), 0)::int AS n_dup_ping
            FROM feed_fetches WHERE fetched_at > to_timestamp(%(lo)s) AND fetched_at <= to_timestamp(%(now)s)""",
                        p).fetchone()
        a["ping_gap_p90"] = cur.execute("""
            SELECT percentile_cont(0.9) WITHIN GROUP (ORDER BY gap) AS v FROM (
              SELECT ping_ts, EXTRACT(EPOCH FROM ping_ts - lag(ping_ts) OVER (PARTITION BY vehicle_id ORDER BY ping_ts))
                       ::float8 AS gap
              FROM raw_pings WHERE vehicle_id IS NOT NULL
                AND ping_ts > to_timestamp(%(lo)s - %(max_gap)s) AND ping_ts <= to_timestamp(%(now)s)) g
            WHERE ping_ts > to_timestamp(%(lo)s) AND gap > 0 AND gap <= %(max_gap)s""", p).fetchone()["v"]
        series = cur.execute("""
            SELECT EXTRACT(EPOCH FROM hour_start) AS hour_start, n_fetches, freshness_median_s, duplicate_ratio,
                   ping_gap_p90_s, missing_trip_rate, stale_share, invalid_share
            FROM feed_hourly WHERE hour_start > to_timestamp(%(lo)s - 3600) AND hour_start <= to_timestamp(%(now)s)
            ORDER BY hour_start""", p).fetchall()
    checks = []
    for key, (lab, unit, plain) in _CHECKS.items():
        v = a[key]
        checks.append({"key": key, "label": lab, "value": v, "unit": unit, "status": health_status(key, v),
                       "threshold_text": _threshold_text(key, unit),
                       "plain": "No data in the last 24 hours." if v is None else plain.format(v=v, p=f"{v:.1%}")})
    totals = {k: a[k] for k in ("n_fetches", "n_duplicate_fetches", "n_kept", "n_stale", "n_invalid", "n_dup_ping")}
    return {"window_start": ist_iso(p["lo"]), "window_end": ist_iso(now), "checks": checks,
            "series": [s | {"hour_start": ist_iso(s["hour_start"])} for s in series], "totals": totals}


# ---------------------------------------------------------------- back-test

def backtest(conn) -> dict | None:
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute("SELECT horizon_min, n, mae_s, baseline_mae_s, coverage, median_width_s, holdout_date "
                           "FROM backtest_summary ORDER BY horizon_min").fetchall()
    if not rows or rows[0]["horizon_min"] != 0:
        return None
    holdout = rows[0]["holdout_date"]
    for r in rows:
        del r["holdout_date"]
    pooled = rows[0]
    cov, mae, base = pooled["coverage"], pooled["mae_s"], pooled["baseline_mae_s"]
    gain = 1 - mae / base if base else 0.0
    status = "below target" if cov < settings.TARGET_COVERAGE else "at or above target"
    verdict = (f"Buses arrive within this 10th-90th percentile range about {round(cov * 100)}% of the time in our back-test "
               f"(measured coverage {cov * 100:.1f}% against an {round(settings.TARGET_COVERAGE * 100)}% target, {status}; "
               f"n = {pooled['n']:,} arrivals on {holdout.isoformat()}). Our central estimate was "
               f"{round(abs(gain) * 100)}% {'closer than' if gain >= 0 else 'further from the truth than'} "
               "a simple distance-over-speed guess.")
    if cov < 0.70:  # METHODOLOGY §6
        verdict += " Our ranges are too narrow. Treat them as optimistic."
    return {"holdout_date": holdout.isoformat(), "target_coverage": settings.TARGET_COVERAGE,
            "pooled": pooled, "horizons": rows[1:], "verdict_text": verdict}
