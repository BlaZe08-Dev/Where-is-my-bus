"""SQL per endpoint (step 6). One function per endpoint, each taking a connection. Shapes: docs/API.md."""
from __future__ import annotations

import psycopg

# (ok_max, warn_max): value <= ok_max -> ok, <= warn_max -> warn, else bad. Must match API.md threshold_text.
HEALTH_THRESHOLDS: dict[str, tuple[float, float]] = {
    "freshness": (30.0, 90.0),
    "duplicate_ratio": (0.02, 0.10),
    "ping_gap_p90": (45.0, 120.0),
    "missing_trip_rate": (0.02, 0.10),
    "stale_share": (0.02, 0.10),
    "invalid_share": (0.01, 0.05),
}


def health_status(key: str, value: float | None) -> str:
    if value is None:
        return "warn"
    ok, warn = HEALTH_THRESHOLDS[key]
    return "ok" if value <= ok else "warn" if value <= warn else "bad"


def meta(conn: psycopg.Connection) -> dict:
    """/api/meta. Works on an empty DB (defaults), so the app is runnable from step 1."""
    import time

    from worker.config import settings
    from worker.timeutil import ist_iso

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
        "now": ist_iso(time.time()),
        "first_service_date": m.get("first_service_date"),
        "holdout_date": m.get("holdout_date"),
        "n_routes": n_routes,
        "built_at": m.get("built_at"),
    }


def routes(conn, sort: str, order: str, min_samples: int) -> dict:
    raise NotImplementedError("step 6")


def route_detail(conn, route_id: str) -> dict | None:
    raise NotImplementedError("step 6")


def route_hourly(conn, route_id: str) -> dict | None:
    raise NotImplementedError("step 6")


def search_stops(conn, q: str) -> dict:
    raise NotImplementedError("step 6")


def stop_eta(conn, stop_id: str, eta_model) -> dict | None:
    raise NotImplementedError("step 6")


def feed_health(conn) -> dict:
    raise NotImplementedError("step 6")


def backtest(conn) -> dict | None:
    raise NotImplementedError("step 6")
