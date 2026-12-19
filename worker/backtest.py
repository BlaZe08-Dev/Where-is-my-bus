"""Hold-out-day back-test. METHODOLOGY §6 (step 5).

    python -m worker.backtest
"""
from __future__ import annotations

import time
from datetime import UTC, date, datetime, timedelta

import numpy as np
import pandas as pd
import psycopg

from worker.config import settings
from worker.db import copy_rows, get_meta, read_df, truncate
from worker.eta import EtaModel
from worker.timeutil import service_date

_COLS = ["route_id", "stop_id", "trip_id", "horizon_min", "predicted_at", "actual_s",
         "p10_s", "p50_s", "p90_s", "baseline_s", "covered", "fallback_level"]


def holdout_date(conn: psycopg.Connection) -> date:
    yesterday = service_date(int(time.time())) - timedelta(days=1)
    if settings.DATA_MODE == "simulated":
        return date.fromisoformat(get_meta(conn, "holdout_date", yesterday.isoformat()))
    return yesterday


def run_backtest(conn: psycopg.Connection) -> dict:
    """Hold-out = meta.holdout_date (sim) or yesterday (live). EtaModel.load(exclude_date=holdout).
    Writes backtest_results and backtest_summary (horizon 0 = pooled). Returns the pooled summary dict."""
    holdout = holdout_date(conn)
    model = EtaModel.load(conn, exclude_date=holdout)
    arr = read_df(conn, """
        SELECT p.trip_id, p.stop_id, p.route_id, p.stop_sequence, rs.dist_m AS stop_dist,
               EXTRACT(EPOCH FROM p.passed_at)::bigint AS passed_ts, s.reliability_index
        FROM stop_passages p
        JOIN route_stops rs ON rs.route_id = p.route_id AND rs.stop_sequence = p.stop_sequence
        LEFT JOIN (SELECT route_id, avg(reliability_index) AS reliability_index FROM route_metrics
                   WHERE service_date <> %(d)s GROUP BY route_id) s ON s.route_id = p.route_id
        WHERE p.service_date = %(d)s AND p.stop_sequence > 1
        ORDER BY p.trip_id, p.stop_sequence, p.passed_at""", {"d": holdout})
    rng = np.random.default_rng([settings.SIM_SEED, int(holdout.strftime("%Y%m%d"))])
    if len(arr) > settings.BACKTEST_MAX_ARRIVALS:
        arr = arr.iloc[np.sort(rng.choice(len(arr), settings.BACKTEST_MAX_ARRIVALS, replace=False))]
    pings = read_df(conn, """
        SELECT trip_key AS trip_id, EXTRACT(EPOCH FROM ping_ts)::bigint AS ping_ts, dist_m
        FROM trip_pings WHERE service_date = %s ORDER BY ping_ts""", (holdout,))
    # baseline speed (m/s) from training days only: Σ segment length / Σ travel time
    speed = dict(conn.execute("""
        SELECT o.route_id, sum(b.dist_m - a.dist_m) / NULLIF(sum(o.travel_s), 0)
        FROM segment_obs o
        JOIN route_stops a ON a.route_id = o.route_id AND a.stop_sequence = o.from_seq
        JOIN route_stops b ON b.route_id = o.route_id AND b.stop_sequence = o.from_seq + 1
        WHERE o.service_date <> %s GROUP BY o.route_id""", (holdout,)).fetchall())

    rows = []
    for h in settings.BACKTEST_HORIZONS_MIN:
        q = arr.assign(t=arr["passed_ts"] - 60 * h).sort_values("t")
        m = pd.merge_asof(q, pings, left_on="t", right_on="ping_ts", by="trip_id", direction="backward")
        m = m[(m["t"] - m["ping_ts"]) <= settings.STALE_S]  # §6 skips states > 120 s old; NaN (no ping) drops too
        for r in m.itertuples(index=False):
            ri = None if pd.isna(r.reliability_index) else float(r.reliability_index)
            t, ping_ts = int(r.t), int(r.ping_ts)
            res = model.predict(r.route_id, ping_ts, float(r.dist_m), int(r.stop_sequence), t, ri)
            if res is None:
                continue
            actual = float(r.passed_ts - t)
            v = speed.get(r.route_id)
            base = max(ping_ts + (r.stop_dist - r.dist_m) / float(v) - t, 0.0) if v else None
            rows.append((r.route_id, r.stop_id, r.trip_id, h, datetime.fromtimestamp(t, UTC), actual,
                         res.p10_s, res.p50_s, res.p90_s, base, res.p10_s <= actual <= res.p90_s,
                         res.fallback_level))

    truncate(conn, "backtest_results", "backtest_summary")
    copy_rows(conn, "backtest_results", _COLS, rows)
    conn.execute("""
        INSERT INTO backtest_summary (horizon_min, n, mae_s, baseline_mae_s, coverage, median_width_s, holdout_date)
        SELECT COALESCE(horizon_min, 0), count(*), avg(abs(p50_s - actual_s)), avg(abs(baseline_s - actual_s)),
               avg(covered::int), percentile_cont(0.5) WITHIN GROUP (ORDER BY p90_s - p10_s), %s
        FROM backtest_results GROUP BY GROUPING SETS ((horizon_min), ())""", (holdout,))
    conn.commit()
    row = read_df(conn, "SELECT * FROM backtest_summary WHERE horizon_min = 0").iloc[0]
    return {k: (v.isoformat() if isinstance(v, date) else None if pd.isna(v) else float(v))
            for k, v in row.items()}


if __name__ == "__main__":
    from worker.db import connect
    with connect() as c:
        print(run_backtest(c))
