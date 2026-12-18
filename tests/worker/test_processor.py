"""Processor (METHODOLOGY §2): interpolation, trip keys, and passages vs simulator truth."""
from __future__ import annotations

import numpy as np
import pytest

from worker.db import read_df
from worker.processor import interpolate_passages, make_trip_keys


def test_interpolation():
    t = np.array([0, 10, 20, 30])
    d = np.array([0.0, 100.0, 200.0, 300.0])
    # 0 -> i = 0 (first seen at/after the stop): skip; 50 -> halfway 0..10 = 5 s; 250 -> 25 s;
    # 300 -> exactly the last ping, i = 3 -> 20 + 100/100 * 10 = 30 s; 400 never reached: skip
    passed, gap = interpolate_passages(t, d, np.array([0.0, 50.0, 250.0, 300.0, 400.0]), 120)
    np.testing.assert_allclose(passed, [np.nan, 5.0, 25.0, 30.0, np.nan])
    assert gap.tolist() == [0, 0, 0, 0, 0]
    # pings 10 s and 200 s: bracket for 150 m spans 190 s > 120 -> skipped and recorded as a gap
    passed, gap = interpolate_passages(np.array([0, 10, 200, 210]), d, np.array([50.0, 150.0, 250.0]), 120)
    np.testing.assert_allclose(passed, [5.0, np.nan, 205.0])
    assert gap.tolist() == [0, 190, 0]


def test_trip_key_fallback():
    L = 6000.0
    # vehicle V on R01 without trip id: a run 0..5000 m, a drop to 100 m (> 50% of L) -> run 1,
    # then a 25-min silence -> run 2. Plus a row with a trip id and a row with neither id.
    t = np.array([0, 30, 60, 90, 120, 120 + 1500, 0, 0])
    dist = np.array([0, 2000, 5000, 100, 400, 500, 0, 0], float)
    trip = np.array([None, None, None, None, None, None, "T1", None], object)
    route = np.array(["R01"] * 7 + [None], object)
    veh = np.array(["V"] * 6 + ["W", "X"], object)
    order = np.array([3, 0, 5, 1, 4, 2, 6, 7])  # shuffled input: keys must not depend on row order
    keys = make_trip_keys(trip[order], route[order], veh[order], t[order], dist[order], np.full(8, L))
    want = np.array(["R01:V:0", "R01:V:0", "R01:V:0", "R01:V:1", "R01:V:1", "R01:V:2", "T1", None], object)
    assert keys.tolist() == want[order].tolist()


@pytest.mark.slow
def test_passages_match_truth(sim_day):
    conn, truth = sim_day
    sp = read_df(conn, "SELECT trip_id, stop_sequence, EXTRACT(EPOCH FROM passed_at)::float8 AS t FROM stop_passages")
    m = sp.merge(truth, on=["trip_id", "stop_sequence"])
    assert len(m) > 0.8 * len(sp)  # all but the fallback-key trips match by trip_id
    err = (m.t - m.true_arrival_ts).abs()
    assert err.median() < 15, err.describe()


@pytest.mark.slow
def test_route_scores(sim_day):
    conn, _ = sim_day
    rs = read_df(conn, "SELECT route_id, reliability_index, n_headways FROM route_summary")
    assert (rs.reliability_index.notna() & (rs.n_headways > 0)).sum() >= 10  # acceptance 3
    good = rs[rs.route_id.isin(["R01", "R04", "R07", "R10"])].reliability_index.mean()
    poor = rs[rs.route_id.isin(["R03", "R06", "R09", "R12"])].reliability_index.mean()
    assert good > poor
    so = read_df(conn, "SELECT count(*) AS n, min(travel_s) AS lo FROM segment_obs")
    assert so.n[0] > 0 and so.lo[0] >= 0
