"""Simulator (step 2, docs/SIMULATOR.md)."""
from __future__ import annotations

import zipfile
from datetime import date

import numpy as np
import pandas as pd
import pytest
from google.transit import gtfs_realtime_pb2

from worker import geo, simulate
from worker.timeutil import gtfs_time_to_s

SEED = 42
DAY = date(2026, 12, 16)  # a Wednesday


@pytest.fixture(scope="module")
def net():
    return simulate.build_network(SEED)


@pytest.fixture(scope="module")
def plan(net):
    return simulate.build_day_plan(net, DAY, SEED)


@pytest.fixture(scope="module")
def day_feeds(net):
    """Every poll of one simulated day, parsed."""
    src = simulate.SimFeedSource(net, SEED)
    contents = [src.fetch(t).content for t in src.poll_times(DAY)]
    feeds = []
    for c in contents:
        f = gtfs_realtime_pb2.FeedMessage()
        f.ParseFromString(c)
        feeds.append(f)
    return contents, feeds


def test_same_seed_same_bytes(net):
    at = simulate.SimFeedSource(net, SEED).poll_times(DAY)[1000]
    a = simulate.SimFeedSource(simulate.build_network(SEED), SEED).fetch(at).content
    b = simulate.SimFeedSource(net, SEED).fetch(at).content
    assert a == b and len(a) > 100


def test_different_date_different_plan(net, plan):
    other = simulate.build_day_plan(net, date(2026, 12, 17), SEED)
    assert not np.array_equal(plan.lag_s, other.lag_s)
    assert not np.array_equal(plan.trips[0].lat, other.trips[0].lat)
    assert plan.outages != other.outages


def test_network_shape(net):
    assert len(net.routes) == 12
    counts = net.stop_times.groupby("trip_id").size().groupby(net.trips.set_index("trip_id").route_id).max()
    assert counts.between(14, 24).all() and len(counts) == 12
    assert geo.in_bbox(net.shapes.shape_pt_lat, net.shapes.shape_pt_lon).all()
    assert set(net.profiles.values()) == {"good", "fair", "poor"}


def test_route_names_unique_with_distinct_endpoints(net):
    ends = net.routes.route_long_name.str.split(" to ", expand=True)
    assert (ends[0] != ends[1]).all()
    assert net.routes.route_long_name.is_unique
    assert list(net.routes.route_id) == [f"R{i:02d}" for i in range(1, 13)]


def test_static_zip_parses_and_is_monotone(net, tmp_path):
    zip_path = simulate.write_gtfs(net, tmp_path)
    with zipfile.ZipFile(zip_path) as zf:
        assert {"agency.txt", "routes.txt", "stops.txt", "trips.txt", "stop_times.txt", "shapes.txt",
                "calendar.txt"} <= set(zf.namelist())
        st = pd.read_csv(zf.open("stop_times.txt"), dtype={"arrival_time": str})
        trips = pd.read_csv(zf.open("trips.txt"))
    assert set(st.trip_id) == set(trips.trip_id)
    st = st.sort_values(["trip_id", "stop_sequence"])
    secs = st.arrival_time.map(gtfs_time_to_s)
    assert (secs.groupby(st.trip_id).diff().dropna() > 0).all()


def test_day_faults(net, plan, day_feeds):
    contents, feeds = day_feeds
    dup = np.mean([a == b for a, b in zip(contents[1:], contents[:-1], strict=True)])
    assert 0.03 <= dup <= 0.08
    # header timestamps only repeat on true duplicates, so the poller's dedupe is exact
    hdr = np.array([f.header.timestamp for f in feeds])
    same = np.array([a == b for a, b in zip(contents[1:], contents[:-1], strict=True)])
    assert ((hdr[1:] == hdr[:-1]) == same).all()

    assert 0.02 <= np.mean([not t.send_trip_id for t in plan.trips]) <= 0.06
    poor = [r for r, p in net.profiles.items() if p == "poor"]
    assert set(poor) <= {o[0] for o in plan.outages}
    assert {net.profiles[o[0]] for o in plan.outages} <= {"poor", "fair"}
    for rid, o0, o1 in plan.outages:  # blackout: no vehicle of that route pings inside the window
        assert not any(((t.t >= o0) & (t.t < o1)).any() for t in plan.trips if t.route_id == rid)
    ents = [e for f in feeds for e in f.entity]
    zero = sum(e.vehicle.position.latitude == 0 and e.vehicle.position.longitude == 0 for e in ents)
    assert 0 < zero < 0.01 * len(ents)
    # one trip per vehicle at a time, and ghosts never appear
    for f in feeds[::50]:
        vids = [e.vehicle.vehicle.id for e in f.entity]
        assert len(vids) == len(set(vids))
    seen = {e.vehicle.trip.trip_id for e in ents}
    assert not (seen & plan.ghost_trip_ids)


def test_pings_follow_truth(plan):
    """Pings sit on the route; truth arrivals are monotone per trip."""
    tp = plan.trips[0]
    assert np.all(np.diff(tp.t) >= 10)
    assert geo.in_bbox(tp.lat, tp.lon).all()
    tr = plan.truth.sort_values(["trip_id", "stop_sequence"])
    assert (tr.groupby("trip_id").true_arrival_ts.diff().dropna() > 0).all()
