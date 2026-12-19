"""METHODOLOGY §6 on the two_days fixture (day 1 trains, day 2 is held out)."""
from __future__ import annotations

import pytest

from worker.backtest import run_backtest
from worker.db import read_df

pytestmark = pytest.mark.slow


def test_summary_rows(two_days):
    pooled = run_backtest(two_days)
    s = read_df(two_days, "SELECT * FROM backtest_summary ORDER BY horizon_min")
    assert s["horizon_min"].tolist() == [0, 5, 10, 15]
    assert s["coverage"].between(0, 1).all() and (s["n"] > 0).all()
    assert s.loc[0, "n"] == s.loc[1:, "n"].sum()
    assert pooled["n"] == s.loc[0, "n"] and str(s.loc[0, "holdout_date"]) == "2026-12-17"
    r = read_df(two_days, "SELECT * FROM backtest_results")
    assert ((r.p10_s <= r.p50_s) & (r.p50_s <= r.p90_s)).all()
    assert r.baseline_s.notna().all()


def test_no_holdout_leakage(two_days):
    q = "SELECT * FROM backtest_results ORDER BY id"
    run_backtest(two_days)
    before = read_df(two_days, q)
    two_days.execute("UPDATE segment_obs SET travel_s = travel_s * 10 WHERE service_date = '2026-12-17'")
    two_days.commit()
    try:
        run_backtest(two_days)
        after = read_df(two_days, q)
    finally:
        two_days.execute("UPDATE segment_obs SET travel_s = travel_s / 10 WHERE service_date = '2026-12-17'")
        two_days.commit()
    # baseline and ETA learn from day 1 only, so wrecking day 2's segment times changes nothing
    assert after["baseline_s"].tolist() == before["baseline_s"].tolist()
    assert after["p50_s"].tolist() == before["p50_s"].tolist()
