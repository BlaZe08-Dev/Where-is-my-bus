"""The worker service loop. ARCHITECTURE §2. Must never die on a bad fetch (acceptance 1).

Step 1: wait for db, init_schema, log 'ready', sleep.
Step 3: static load + backfill + poll loop.   Step 4: + process every PROCESS_INTERVAL_S.
Step 5: + back-test at start-up and daily 03:00 IST.   Step 8: + live OTD branch.
"""
from __future__ import annotations

import logging
import time

import psycopg

from worker.config import settings
from worker.db import connect, init_schema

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


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    conn = wait_for_db()
    init_schema(conn)
    log.info("ready (data_mode=%s)", settings.DATA_MODE)
    # TODO(step 3+): static load, backfill, poll/process/backtest loop per ARCHITECTURE §2
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
