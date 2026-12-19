"""The worker service loop. ARCHITECTURE §2. Must never die on a bad fetch (acceptance 1).

Step 1: wait for db, init_schema, log 'ready', sleep.
Step 3: static load + backfill + poll loop.   Step 4: + process every PROCESS_INTERVAL_S.
Step 5: + back-test at start-up and daily 03:00 IST.   Step 8: + live OTD branch.
"""
from __future__ import annotations

import logging
import time
from pathlib import Path

import httpx
import psycopg

from worker import backtest, poller, processor, simulate, static_loader
from worker.config import settings
from worker.db import connect, get_meta, init_schema, set_meta
from worker.feed_source import HttpFeedSource
from worker.timeutil import service_date, ts_at

log = logging.getLogger("worker")


def wait_for_db(timeout_s: int = 60) -> psycopg.Connection:
    deadline = time.time() + timeout_s
    while True:
        try:
            return connect()
        except psycopg.OperationalError:
            if time.time() > deadline:
                raise
            time.sleep(2)


def fetch_static_zip(url: str, dest: Path, timeout_s: int = 120) -> Path:
    """Download the static GTFS zip, retrying while the sim server is still starting."""
    deadline = time.time() + timeout_s
    while True:
        try:
            r = httpx.get(url, timeout=settings.FETCH_TIMEOUT_S)
            r.raise_for_status()
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(r.content)
            return dest
        except httpx.HTTPError:
            if time.time() > deadline:
                raise
            time.sleep(2)


def check_mode(conn: psycopg.Connection) -> None:
    """Sim and live rows never share a database (CLAUDE.md hard rule 5)."""
    stored = get_meta(conn, "data_mode")
    if stored and stored != settings.DATA_MODE:
        raise SystemExit(f"database holds {stored} data but DATA_MODE={settings.DATA_MODE}: "
                         f"run `make reset` (or `make reset-live`) first")


def live_feed_source(cfg=settings) -> HttpFeedSource:
    """The OTD VehiclePositions source. Refuses to run without a key; never falls back to sim (SIMULATOR §8)."""
    if not cfg.OTD_KEY:
        raise SystemExit("DATA_MODE=live needs OTD_KEY in .env; refusing to start (no fallback to simulated data)")
    return HttpFeedSource(f"{cfg.OTD_BASE_URL}/api/realtime/VehiclePositions.pb?key={cfg.OTD_KEY}", "otd")


def setup_live(conn: psycopg.Connection) -> HttpFeedSource:
    """Live OTD: static GTFS from OTD_STATIC_GTFS_URL or OTD_STATIC_GTFS_PATH, meta.data_mode=live. SIMULATOR §8."""
    source = live_feed_source()
    if settings.OTD_STATIC_GTFS_URL:
        zip_path = fetch_static_zip(settings.OTD_STATIC_GTFS_URL, Path(settings.DATA_DIR) / "otd_static.zip")
    elif settings.OTD_STATIC_GTFS_PATH:
        zip_path = Path(settings.OTD_STATIC_GTFS_PATH)
    else:
        raise SystemExit("DATA_MODE=live needs OTD_STATIC_GTFS_URL or OTD_STATIC_GTFS_PATH")
    log.info("static GTFS loaded: %s", static_loader.load_gtfs(conn, zip_path))
    today = service_date(int(time.time())).isoformat()
    for k, v in dict(data_mode="live", city_name="Delhi",
                     first_service_date=get_meta(conn, "first_service_date", today)).items():
        set_meta(conn, k, v)
    conn.commit()
    return source


def setup(conn: psycopg.Connection) -> HttpFeedSource:
    """Static load (+ backfill in sim mode). Returns the feed source to poll. ARCHITECTURE §2."""
    check_mode(conn)
    if settings.DATA_MODE == "live":
        return setup_live(conn)
    if settings.DATA_MODE != "simulated":
        raise SystemExit(f"unknown DATA_MODE={settings.DATA_MODE!r}; use simulated or live")
    zip_path = fetch_static_zip(f"{settings.SIM_URL}/gtfs/static.zip", Path(settings.DATA_DIR) / "gtfs_static.zip")
    log.info("static GTFS loaded: %s", static_loader.load_gtfs(conn, zip_path))
    with conn.cursor() as cur:
        cur.execute("SELECT NOT EXISTS (SELECT 1 FROM raw_pings)")
        empty = cur.fetchone()[0]
    if empty:
        t0 = time.time()
        simulate.backfill(settings.SIM_BACKFILL_DAYS)
        log.info("backfill of %d days done in %.0f s", settings.SIM_BACKFILL_DAYS, time.time() - t0)
    return HttpFeedSource(f"{settings.SIM_URL}/api/realtime/VehiclePositions.pb?key=sim", "sim")


def run_stage(conn: psycopg.Connection, name: str, fn) -> psycopg.Connection:
    """fn(conn), logged; a failure is logged and the loop carries on. Returns a usable connection."""
    try:
        log.info("%s done: %s", name, fn(conn))
    except Exception:
        log.exception("%s failed", name)
        try:
            conn.rollback()
        except psycopg.Error:
            conn = wait_for_db()
    return conn


def next_backtest_ts(now: float) -> int:
    """The next 03:00 IST after `now` (unix seconds)."""
    t = ts_at(service_date(int(now)), 3 * 3600)
    return t if t > now else t + 86400


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # one line per poll is enough
    conn = wait_for_db()
    init_schema(conn)
    log.info("ready (data_mode=%s)", settings.DATA_MODE)
    run_loop(conn, setup(conn))


def run_loop(conn: psycopg.Connection, source) -> None:
    """Process + back-test once, then poll/process/back-test/prune forever. Shared with worker.cloud."""
    state = poller.PollerState()
    next_prune = time.monotonic() + 3600
    conn = run_stage(conn, "process", processor.run_all)  # start-up: process, then back-test
    conn = run_stage(conn, "backtest", backtest.run_backtest)
    next_process = time.monotonic() + settings.PROCESS_INTERVAL_S
    next_backtest = next_backtest_ts(time.time())
    while True:
        started = time.monotonic()
        if started >= next_process:
            next_process = started + settings.PROCESS_INTERVAL_S
            conn = run_stage(conn, "process", processor.run_all)
            started = time.monotonic()
        if time.time() >= next_backtest:
            next_backtest = next_backtest_ts(time.time())
            conn = run_stage(conn, "backtest", backtest.run_backtest)
            started = time.monotonic()
        try:
            row = poller.ingest_fetch(conn, source, state)
            log.info("fetch http=%s entities=%s kept=%s dup=%s", row["http_status"], row["n_entities"],
                     row["n_kept"], row["is_duplicate"])
            if started >= next_prune:
                log.info("pruned %d raw_pings", poller.prune_raw_pings(conn, settings.RAW_RETENTION_DAYS))
                next_prune = started + 3600
        except Exception:  # never die on a bad fetch (acceptance 1)
            log.exception("poll failed")
            try:
                conn.rollback()
            except psycopg.Error:
                conn = wait_for_db()
        time.sleep(max(0.0, settings.POLL_INTERVAL_S - (time.monotonic() - started)))


if __name__ == "__main__":
    main()
