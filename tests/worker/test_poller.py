"""Poller (METHODOLOGY §1, acceptance 2). Hand-built FeedMessages; no wall clock."""
from __future__ import annotations

from google.transit import gtfs_realtime_pb2

from worker import poller
from worker.feed_source import FetchResult

FEED_TS = 1_800_000_000
LAT, LON = 28.6139, 77.2090  # CITY_CENTER, inside the bbox


def make_feed(feed_ts: int, entities: list[dict]) -> bytes:
    feed = gtfs_realtime_pb2.FeedMessage()
    feed.header.gtfs_realtime_version = "2.0"
    feed.header.timestamp = feed_ts
    for i, e in enumerate(entities):
        ent = feed.entity.add()
        ent.id = str(i)
        v = ent.vehicle
        v.vehicle.id = e.get("vid", "")
        v.trip.trip_id = e.get("trip", "")
        v.trip.route_id = "R01"
        v.position.latitude = e.get("lat", LAT)
        v.position.longitude = e.get("lon", LON)
        if e.get("ts") is not None:
            v.timestamp = e["ts"]
    ent = feed.entity.add()  # an alert-only entity: not a vehicle, must be ignored
    ent.id = "alert"
    ent.alert.header_text.translation.add().text = "x"
    return feed.SerializeToString()


# 9 vehicle entities: 3 invalid, 1 stale, 5 kept (2 of them without a trip id, 1 without a timestamp)
ENTITIES = [
    dict(vid="A", trip="T1", ts=FEED_TS - 10),
    dict(vid="B", trip="T2", ts=FEED_TS - 120),       # exactly STALE_S: kept
    dict(vid="C", trip="", ts=FEED_TS - 5),           # missing trip
    dict(vid="D", trip="", ts=None),                  # missing trip + no ping_ts -> takes feed_ts
    dict(vid="E", trip="T5", ts=FEED_TS - 30),
    dict(vid="F", trip="T6", ts=FEED_TS - 121),       # stale
    dict(vid="", trip="T7", ts=FEED_TS - 10),         # invalid: no vehicle id
    dict(vid="H", trip="T8", ts=FEED_TS, lat=0.0, lon=0.0),   # invalid: zero coords
    dict(vid="I", trip="T9", ts=FEED_TS, lat=19.07, lon=72.87),  # invalid: Mumbai, outside CITY_BBOX
]


class FakeSource:
    source = "sim"

    def __init__(self, payloads: list[bytes | None]):
        self.payloads = list(payloads)

    def fetch(self, at_ts: int | None = None) -> FetchResult:
        content = self.payloads.pop(0)
        return FetchResult(content, 200 if content is not None else 0, 50, at_ts, self.source,
                           None if content is not None else "ConnectTimeout")


def test_parse_and_clean_counts():
    feed_ts, rows = poller.parse_feed(make_feed(FEED_TS, ENTITIES))
    assert feed_ts == FEED_TS and len(rows) == 9
    assert rows[2].trip_id is None  # '' -> None
    c = poller.clean_entities(feed_ts, rows)
    assert (len(c.kept), c.n_stale, c.n_invalid, c.n_missing_trip) == (5, 1, 3, 2)
    assert next(r for r in c.kept if r.vehicle_id == "D").ping_ts == FEED_TS


def _counts(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT count(*), count(*) FILTER (WHERE trip_id IS NULL), count(geom) FROM raw_pings")
        return cur.fetchone()


def test_ingest_duplicate_snapshot_and_dup_pings(clean_db):
    snap = make_feed(FEED_TS, ENTITIES)
    # same pings, new header timestamp: every kept ping is a repeat
    resent = make_feed(FEED_TS + 30, ENTITIES[:5])
    src = FakeSource([snap, snap, resent, None])
    state = poller.PollerState()

    first = poller.ingest_fetch(clean_db, src, state, at_ts=FEED_TS + 20)
    assert not first["is_duplicate"]
    assert (first["n_entities"], first["n_kept"], first["n_stale"], first["n_invalid"],
            first["n_dup_ping"], first["n_missing_trip"]) == (9, 5, 1, 3, 0, 2)
    assert _counts(clean_db) == (5, 2, 5)

    dup = poller.ingest_fetch(clean_db, src, state, at_ts=FEED_TS + 50)   # replayed byte-for-byte
    assert dup["is_duplicate"] and dup["n_kept"] == 0
    assert _counts(clean_db) == (5, 2, 5)                                 # 0 pings stored

    again = poller.ingest_fetch(clean_db, src, state, at_ts=FEED_TS + 80)
    assert not again["is_duplicate"]
    # +30 s header: B is now 150 s old -> stale; D (no ping_ts) takes the new feed_ts -> a new ping.
    # kept A, C, D, E; A, C, E are repeats -> n_dup_ping 3, one new row (D, missing trip)
    assert (again["n_kept"], again["n_stale"], again["n_dup_ping"]) == (4, 1, 3)
    assert _counts(clean_db) == (6, 3, 6)

    failed = poller.ingest_fetch(clean_db, src, state, at_ts=FEED_TS + 110)
    assert (failed["http_status"], failed["n_entities"], failed["feed_ts"]) == (0, 0, None)

    with clean_db.cursor() as cur:
        cur.execute("SELECT count(*), count(*) FILTER (WHERE is_duplicate), sum(n_dup_ping) FROM feed_fetches")
        assert cur.fetchone() == (4, 1, 3)  # one row per fetch, failures included


def test_prune_raw_pings(clean_db):
    src = FakeSource([make_feed(FEED_TS, ENTITIES)])
    poller.ingest_fetch(clean_db, src, poller.PollerState(), at_ts=FEED_TS)
    # FEED_TS is in 2027; nothing is older than 7 days, then everything is "older" than -10000 days
    assert poller.prune_raw_pings(clean_db, 7) == 0
    assert poller.prune_raw_pings(clean_db, -10_000) == 5


def test_prune_leaves_no_ghost_windows_for_pruned_hours(clean_db):
    from worker.metrics import build_ghost_windows

    with clean_db.cursor() as cur:
        cur.execute("INSERT INTO gtfs_calendar VALUES ('WK', 1, 1, 1, 1, 1, 1, 1, '20200101', '20401231')")
        cur.execute("INSERT INTO gtfs_trips VALUES ('T', 'R', 'WK', NULL, 0)")
        cur.execute("INSERT INTO gtfs_stop_times (trip_id, stop_sequence, stop_id, departure_s) "
                    "VALUES ('T', 1, 's1', 0), ('T', 2, 's2', 86000)")
        # old fetches (30 d ago, pings already gone) + recent fetches with a bus pinging
        for lo, hi, pings in (("30 days", "30 days' + interval '3 hours", False), ("3 hours", "10 minutes", True)):
            cur.execute(f"""INSERT INTO feed_fetches (fetched_at, feed_ts, n_entities, is_duplicate, http_status, source)
                            SELECT t, t, 1, false, 200, 'sim' FROM generate_series(
                              now() - interval '{lo}', now() - interval '{hi}', interval '1 minute') t""")
            if pings:
                cur.execute("""INSERT INTO raw_pings (feed_ts, ping_ts, vehicle_id, route_id, lat, lon)
                               SELECT t, t, 'V', 'R', 28.6, 77.2 FROM generate_series(
                                 now() - interval '3 hours', now() - interval '10 minutes', interval '1 minute') t""")
    clean_db.commit()
    poller.prune_raw_pings(clean_db, 14)
    build_ghost_windows(clean_db)
    with clean_db.cursor() as cur:
        cur.execute("SELECT count(*) FROM ghost_windows WHERE window_start < now() - interval '14 days'")
        assert cur.fetchone()[0] == 0
        cur.execute("SELECT count(*) FROM ghost_windows WHERE is_ghost")
        assert cur.fetchone()[0] == 0
