"""Shared fixtures (docs/TESTING.md §3). Tests NEVER touch the main database."""
from __future__ import annotations

from datetime import date

import pytest

from worker.config import settings

ALL_TABLES = [
    "meta", "gtfs_routes", "gtfs_stops", "gtfs_trips", "gtfs_stop_times", "gtfs_shapes", "gtfs_calendar",
    "route_shapes", "route_stops", "sched_headways", "raw_pings", "feed_fetches", "trip_pings", "stop_passages",
    "passage_gaps", "headways", "ghost_windows", "route_metrics", "route_summary", "feed_hourly", "segment_obs",
    "segment_times", "route_pace", "backtest_results", "backtest_summary",
]


@pytest.fixture(scope="session")
def db():
    """Connection to bustruth_test with the schema applied. Skips if the test DB is unreachable."""
    psycopg = pytest.importorskip("psycopg")
    from worker.db import connect, init_schema

    assert "bustruth_test" in settings.TEST_DATABASE_URL, "tests must use the test database"
    try:
        conn = connect(settings.TEST_DATABASE_URL)
    except psycopg.OperationalError as e:
        pytest.skip(f"test database unavailable: {e}")
    init_schema(conn)
    yield conn
    conn.close()


@pytest.fixture
def clean_db(db):
    with db.cursor() as cur:
        cur.execute(f"TRUNCATE {', '.join(ALL_TABLES)} RESTART IDENTITY")
    db.commit()
    return db


SIM_DAY = date(2026, 12, 16)  # a Wednesday


@pytest.fixture(scope="session")
def sim_day(db, tmp_path_factory):
    """build_network + backfill ONE weekday + processor.run_all. Returns (conn, truth DataFrame).
    Any later test using clean_db wipes it, so keep sim_day tests together."""
    from worker import poller, processor, simulate, static_loader

    with db.cursor() as cur:
        cur.execute(f"TRUNCATE {', '.join(ALL_TABLES)} RESTART IDENTITY")
    db.commit()
    net = simulate.build_network(settings.SIM_SEED)
    static_loader.load_gtfs(db, simulate.write_gtfs(net, tmp_path_factory.mktemp("gtfs")))
    src = simulate.SimFeedSource(net, settings.SIM_SEED)
    state = poller.PollerState()
    for at in src.poll_times(SIM_DAY):
        poller.ingest_fetch(db, src, state, at)
    processor.run_all(db)
    return db, src.plan(SIM_DAY).truth


@pytest.fixture(scope="session")
def two_days(db, tmp_path_factory):
    """Two weekdays (SIM_DAY and the day after) + processor.run_all; meta.holdout_date = day 2. Returns conn.
    Wipes the DB like sim_day, so only test_backtest.py uses it."""
    from datetime import timedelta

    from worker import poller, processor, simulate, static_loader
    from worker.db import set_meta

    with db.cursor() as cur:
        cur.execute(f"TRUNCATE {', '.join(ALL_TABLES)} RESTART IDENTITY")
    db.commit()
    net = simulate.build_network(settings.SIM_SEED)
    static_loader.load_gtfs(db, simulate.write_gtfs(net, tmp_path_factory.mktemp("gtfs2")))
    src = simulate.SimFeedSource(net, settings.SIM_SEED)
    state = poller.PollerState()
    days = [SIM_DAY, SIM_DAY + timedelta(days=1)]
    for d in days:
        for at in src.poll_times(d):
            poller.ingest_fetch(db, src, state, at)
    processor.run_all(db)
    set_meta(db, "holdout_date", days[1].isoformat())
    return db
