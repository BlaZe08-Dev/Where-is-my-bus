"""Live OTD branch (BUILD_PLAN step 8, SIMULATOR §8). No real key: a stub HTTP server serves a FeedMessage."""
from __future__ import annotations

import dataclasses
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from google.transit import gtfs_realtime_pb2

from worker import poller, run
from worker.config import settings

FEED_TS = 1_800_000_000
LAT, LON = 28.6139, 77.2090


def otd_feed() -> bytes:
    """Three vehicles: full ids, trip_id only (route from gtfs_trips), neither."""
    feed = gtfs_realtime_pb2.FeedMessage()
    feed.header.gtfs_realtime_version = "2.0"
    feed.header.timestamp = FEED_TS
    for vid, trip, route in [("A", "T1", "R01"), ("B", "T2", ""), ("C", "", "")]:
        v = feed.entity.add(id=vid).vehicle
        v.vehicle.id, v.trip.trip_id, v.trip.route_id = vid, trip, route
        v.position.latitude, v.position.longitude, v.timestamp = LAT, LON, FEED_TS - 5
    return feed.SerializeToString()


@pytest.fixture
def stub_otd():
    """Serves /api/realtime/VehiclePositions.pb; ?key=bad -> 403, ?key=garbage -> undecodable bytes."""
    seen: list[str] = []

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.path)
            if "key=bad" in self.path:
                self.send_response(403), self.end_headers()
                return
            body = b"not a protobuf \xff\xfe" if "key=garbage" in self.path else otd_feed()
            self.send_response(200), self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}", seen
    srv.shutdown()


def test_live_without_key_refuses():
    with pytest.raises(SystemExit, match="OTD_KEY"):
        run.live_feed_source(dataclasses.replace(settings, OTD_KEY=""))


def test_live_ingest_stores_otd_pings(clean_db, stub_otd):
    url, seen = stub_otd
    with clean_db.cursor() as cur:
        cur.execute("INSERT INTO gtfs_trips (trip_id, route_id) VALUES ('T2', 'R07')")
    clean_db.commit()
    src = run.live_feed_source(dataclasses.replace(settings, OTD_BASE_URL=url, OTD_KEY="testkey"))
    assert "testkey" not in repr(src)  # never print the key
    row = poller.ingest_fetch(clean_db, src, poller.PollerState())
    assert seen == ["/api/realtime/VehiclePositions.pb?key=testkey"]
    assert (row["source"], row["http_status"], row["n_kept"], row["n_missing_trip"]) == ("otd", 200, 3, 1)
    with clean_db.cursor() as cur:
        cur.execute("SELECT vehicle_id, route_id FROM raw_pings ORDER BY 1")
        assert cur.fetchall() == [("A", "R01"), ("B", "R07"), ("C", None)]
        cur.execute("SELECT source, count(*) FROM feed_fetches GROUP BY 1")
        assert cur.fetchall() == [("otd", 1)]


def test_live_bad_fetches_still_logged(clean_db, stub_otd):
    """Acceptance 1: a 403 and an undecodable body each leave one feed_fetches row and raise nothing."""
    url, _ = stub_otd
    state = poller.PollerState()
    for i, key in enumerate(("bad", "garbage")):
        time.sleep(1.1 * i)  # feed_fetches.fetched_at (whole seconds) is the primary key
        src = run.live_feed_source(dataclasses.replace(settings, OTD_BASE_URL=url, OTD_KEY=key))
        poller.ingest_fetch(clean_db, src, state)
    with clean_db.cursor() as cur:
        cur.execute("SELECT http_status, n_entities, source FROM feed_fetches ORDER BY fetched_at")
        assert cur.fetchall() == [(403, 0, "otd"), (200, 0, "otd")]


def test_check_mode_refuses_mixing(clean_db, monkeypatch):
    from worker.db import set_meta
    set_meta(clean_db, "data_mode", "simulated")
    clean_db.commit()
    monkeypatch.setattr(run, "settings", dataclasses.replace(settings, DATA_MODE="live"))
    with pytest.raises(SystemExit, match="make reset"):
        run.check_mode(clean_db)
