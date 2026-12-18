"""Static loader (step 3) on the seed-42 synthetic network."""
from __future__ import annotations

import numpy as np
import pytest

from worker import simulate, static_loader
from worker.db import read_df

SEED = 42


@pytest.fixture(scope="module")
def net():
    return simulate.build_network(SEED)


@pytest.fixture
def loaded(clean_db, net, tmp_path):
    counts = static_loader.load_gtfs(clean_db, simulate.write_gtfs(net, tmp_path))
    return clean_db, counts


def test_counts_and_geometry(loaded, net):
    conn, counts = loaded
    assert counts["gtfs_routes"] == len(net.routes) == 12
    assert counts["gtfs_stop_times"] == len(net.stop_times)
    assert counts["route_shapes"] == 12
    assert counts["route_stops"] == net.stop_times.groupby("trip_id").size().groupby(
        net.trips.set_index("trip_id").route_id).first().sum()
    df = read_df(conn, "SELECT (SELECT count(*) FROM gtfs_stops WHERE geom IS NULL) AS no_geom, "
                       "(SELECT count(*) FROM gtfs_stop_times WHERE departure_s IS NULL) AS no_dep")
    assert df.no_geom[0] == 0 and df.no_dep[0] == 0


def test_route_stops_dist_strictly_increasing(loaded):
    conn, _ = loaded
    rs = read_df(conn, "SELECT route_id, dist_m, (SELECT length_m FROM route_shapes s WHERE s.route_id = r.route_id) "
                       "AS length_m FROM route_stops r ORDER BY route_id, stop_sequence")
    for rid, g in rs.groupby("route_id"):
        d = g.dist_m.to_numpy()
        assert (np.diff(d) > 0).all(), rid
        assert d[0] < 50 and d[-1] > g.length_m.iloc[0] - 50, rid  # stops sit at the shape's ends


def test_sched_headways_equal_configured(loaded, net):
    conn, _ = loaded
    sh = read_df(conn, "SELECT route_id, day_type, min(headway_s) AS lo, max(headway_s) AS hi "
                       "FROM sched_headways GROUP BY 1, 2")
    assert len(sh) == 24  # 12 routes x 2 day types
    for r in sh.itertuples():
        want = net.headway_min[r.route_id] * 60
        if r.day_type == "weekend":
            want = int(want * simulate.WEEKEND_HEADWAY_X)
        assert r.lo == r.hi == want, (r.route_id, r.day_type)


def test_load_is_idempotent(loaded, net, tmp_path):
    conn, first = loaded
    assert static_loader.load_gtfs(conn, simulate.write_gtfs(net, tmp_path / "again")) == first
