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

from worker import poller, processor, simulate, static_loader
from worker.config import settings
from worker.db import connect, init_schema
from worker.feed_source import HttpFeedSource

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


def setup(conn: psycopg.Connection) -> HttpFeedSource:
    """Static load + backfill (sim mode). Returns the live feed source. ARCHITECTURE §2."""
    if settings.DATA_MODE != "simulated":
        raise SystemExit("live mode arrives in step 8; set DATA_MODE=simulated")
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


def run_process(conn: psycopg.Connection) -> psycopg.Connection:
    """processor.run_all, logged; a failure is logged and the loop carries on. Returns a usable connection."""
    try:
        log.info("process done: %s", processor.run_all(conn))
    except Exception:
        log.exception("process failed")
        try:
            conn.rollback()
        except psycopg.Error:
            conn = wait_for_db()
    return conn


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # one line per poll is enough
    conn = wait_for_db()
    init_schema(conn)
    log.info("ready (data_mode=%s)", settings.DATA_MODE)
    source = setup(conn)
    state = poller.PollerState()
    next_prune = time.monotonic() + 3600
    next_process = time.monotonic()  # process once at start-up, then every PROCESS_INTERVAL_S
    while True:
        started = time.monotonic()
        if started >= next_process:
            next_process = started + settings.PROCESS_INTERVAL_S
            conn = run_process(conn)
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
