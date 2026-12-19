"""METHODOLOGY §5: EtaModel.predict on hand-built pools (no DB)."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from tests.conftest import SIM_DAY
from worker.eta import EtaModel, estimate_rho
from worker.timeutil import ts_at

# route R: 6 stops, 500 m apart; ping at 08:30 IST on a weekday
SEQ = np.arange(1, 7)
DIST = np.arange(6) * 500.0
PING = ts_at(SIM_DAY, 8 * 3600 + 1800)
HOUR, DT = 8, "weekday"


def model(seg_n=30, hour_pace_n=30, allday_n=30, seg_value=None, seed=1):
    rng = np.random.default_rng(0)
    seg = {("R", int(s), HOUR, DT): (np.full(seg_n, seg_value) if seg_value else rng.uniform(60, 180, seg_n))
           for s in SEQ[:-1]}
    pace = {("R", HOUR, DT): rng.uniform(0.1, 0.4, hour_pace_n), ("R", -1, DT): rng.uniform(0.1, 0.4, allday_n)}
    return EtaModel({"R": (SEQ, DIST)}, seg, pace, seed=seed)


def test_hand_calculation():
    # bus at 250 m (half of segment 1->2), target stop 4: total = 0.5*100 + 100 + 100 = 250 s; now = ping + 50
    r = model(seg_value=100.0).predict("R", PING, 250.0, 4, PING + 50, 80)
    assert (r.p10_s, r.p50_s, r.p90_s) == (200.0, 200.0, 200.0)
    assert r.fallback_level == 0 and r.confidence == "high" and r.ping_age_s == 50
    assert r.text == "about 3 min (3-4)"   # round(200/60)=3, floor 3, ceil 4


def test_quantile_order_property():   # acceptance 6: 200 random states
    m = model()
    rng = np.random.default_rng(7)
    for _ in range(200):
        stop = int(rng.integers(2, 7))
        dist = float(rng.uniform(0, DIST[stop - 1] - 31))
        age = int(rng.integers(0, 400))
        ri = None if rng.random() < 0.2 else float(rng.uniform(0, 100))
        r = m.predict("R", PING, dist, stop, PING + age, ri)
        assert r is not None and 0 <= r.p10_s <= r.p50_s <= r.p90_s
        assert r.p10_min <= r.eta_min <= r.p90_min


def test_passed_stop_is_none():
    m = model()
    assert m.predict("R", PING, 1600.0, 4, PING, 80) is None   # stop 4 is at 1500 m
    assert m.predict("R", PING, 1500.0, 4, PING, 80) is None   # exactly at the stop counts as passed
    assert m.predict("R", PING, 1471.0, 4, PING, 80) is None   # within PASSED_STOP_M (30 m) counts as passed
    assert m.predict("R", PING, 1469.0, 4, PING, 80) is not None
    assert m.predict("X", PING, 0.0, 4, PING, 80) is None      # unknown route


@pytest.mark.parametrize("seg_n,hour_n,level", [(20, 30, 0), (19, 20, 1), (19, 19, 2), (0, 0, 2)])
def test_fallback_levels(seg_n, hour_n, level):
    r = model(seg_n=seg_n, hour_pace_n=hour_n).predict("R", PING, 0.0, 6, PING, 80)
    assert r.fallback_level == level


def test_no_samples_at_all_is_none():
    assert model(seg_n=0, hour_pace_n=0, allday_n=0).predict("R", PING, 0.0, 3, PING, 80) is None


@pytest.mark.parametrize("age,ri,expected", [(30, 80, "high"), (60, 75, "high"), (61, 80, "medium"),
                                             (30, 74, "medium"), (30, None, "medium"), (30, 49, "low"),
                                             (181, 80, "low")])
def test_confidence_rules(age, ri, expected):
    assert model().predict("R", PING, 0.0, 6, PING + age, ri).confidence == expected


def test_confidence_low_on_fallback_2():
    assert model(seg_n=0, hour_pace_n=0).predict("R", PING, 0.0, 6, PING, 90).confidence == "low"


def test_low_confidence_widens():
    # same seed, same draws: medium (age 100) vs low (age 200) differ by a 100 s shift + 25% widening each side
    med = model().predict("R", PING, 0.0, 6, PING + 100, 60)
    low = model().predict("R", PING, 0.0, 6, PING + 200, 60)
    assert med.confidence == "medium" and low.confidence == "low"
    assert low.p50_s == pytest.approx(med.p50_s - 100)
    assert low.p10_s == pytest.approx(med.p10_s - 100 - 0.25 * (med.p50_s - med.p10_s))
    assert low.p90_s == pytest.approx(med.p90_s - 100 + 0.25 * (med.p90_s - med.p50_s))


def _obs(trip_factor_sd: float, n_trips: int = 200) -> pd.DataFrame:
    """n_trips trips over segments 1..5 of route R at 08:00; travel = 100 + trip factor + noise."""
    rng = np.random.default_rng(3)
    f = rng.normal(0, trip_factor_sd, n_trips)
    rows = [("R", s, HOUR, DT, 100 + f[t] + rng.normal(0, 10), f"T{t}", SIM_DAY)
            for t in range(n_trips) for s in range(1, 6)]
    return pd.DataFrame(rows, columns=["route_id", "from_seq", "hour_of_day", "day_type", "travel_s",
                                       "trip_id", "service_date"])


def test_estimate_rho():
    # trip factor sd 100 vs noise sd 10: ranks almost identical along the trip -> clipped to 0.9
    assert estimate_rho(_obs(100.0)) == pytest.approx(0.9)
    assert estimate_rho(_obs(0.0)) < 0.15      # no trip factor: near zero (clipped at 0 if negative)
    assert estimate_rho(_obs(0.0).iloc[:0]) == 0.0


def test_correlation_widens_range():
    # same pools and seed; a shared trip factor makes slow segments come together, so p90 - p10 grows
    m0, m9 = model(seed=5), model(seed=5)
    m9.rho = 0.9
    r0 = m0.predict("R", PING, 0.0, 6, PING, 80)
    r9 = m9.predict("R", PING, 0.0, 6, PING, 80)
    assert r9.p90_s - r9.p10_s > 1.5 * (r0.p90_s - r0.p10_s)
    assert 0 <= r9.p10_s <= r9.p50_s <= r9.p90_s


def test_arriving_now():
    # 30 m left of a 500 m segment of exactly 100 s: total 6 s, p90 ceil = 1 min -> "arriving now"
    r = model(seg_value=100.0).predict("R", PING, 1350.0, 4, PING, 80)
    assert (r.eta_min, r.p10_min, r.p90_min, r.text) == (0, 0, 1, "arriving now")
    r = model(seg_value=100.0).predict("R", PING, 1350.0, 4, PING + 30, 80)   # eta clipped to 0
    assert (r.eta_min, r.p10_min, r.p90_min, r.text) == (0, 0, 1, "arriving now")
    r = model(seg_value=100.0).predict("R", PING, 1000.0, 4, PING, 80)        # 100 s: p90 ceil = 2 min
    assert r.text == "about 2 min (1-2)"
