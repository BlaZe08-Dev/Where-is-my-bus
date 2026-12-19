"""All-in-one entrypoint for Render's free tier: uvicorn + the worker loop in one process (step 10).

uvicorn starts first so /api/health answers while a background thread loads, backfills and polls.
The feed is the in-process simulator (no sim HTTP server). Local docker compose does not use this.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from pathlib import Path

import uvicorn

from worker import run, simulate, static_loader
from worker.config import settings
from worker.db import get_meta, init_schema

log = logging.getLogger("cloud")


def setup_cloud(conn) -> simulate.SimFeedSource:
    """Schema is already applied. Static GTFS from the in-process sim, backfill if empty, return the feed."""
    run.check_mode(conn)
    if settings.DATA_MODE != "simulated":
        raise SystemExit("worker.cloud serves simulated data only (DATA_MODE=simulated)")
    net = simulate.build_network(settings.SIM_SEED)
    zip_path = simulate.write_gtfs(net, Path(settings.DATA_DIR))
    log.info("static GTFS loaded: %s", static_loader.load_gtfs(conn, zip_path))
    if not get_meta(conn, "holdout_date"):  # backfill sets this last, so unset = never finished (the instance can die mid-way)
        with conn.cursor() as cur:
            cur.execute("TRUNCATE raw_pings, feed_fetches")
        conn.commit()
        t0 = time.time()
        simulate.backfill(settings.SIM_BACKFILL_DAYS)  # one simulated day in memory at a time
        log.info("backfill of %d days done in %.0f s", settings.SIM_BACKFILL_DAYS, time.time() - t0)
    return simulate.SimFeedSource(net, settings.SIM_SEED)


def background(server: uvicorn.Server) -> None:
    while not server.started:
        time.sleep(0.5)
    while True:  # a failure here must never take the web server down; retry from scratch (idempotent)
        try:
            conn = run.wait_for_db()
            init_schema(conn)
            run.run_loop(conn, setup_cloud(conn))
        except (Exception, SystemExit):
            log.exception("background worker failed; retrying in 60 s")
            time.sleep(60)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    server = uvicorn.Server(uvicorn.Config("api.main:app", host="0.0.0.0", port=int(os.environ.get("PORT", "10000"))))
    threading.Thread(target=background, args=(server,), daemon=True).start()
    server.run()


if __name__ == "__main__":
    main()
