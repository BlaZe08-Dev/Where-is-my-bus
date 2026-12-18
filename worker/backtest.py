"""Hold-out-day back-test. METHODOLOGY §6 (step 5).

    python -m worker.backtest
"""
from __future__ import annotations

import psycopg


def run_backtest(conn: psycopg.Connection) -> dict:
    """Hold-out = meta.holdout_date (sim) or yesterday (live). EtaModel.load(exclude_date=holdout).
    Writes backtest_results and backtest_summary (horizon 0 = pooled). Returns the pooled summary dict."""
    raise NotImplementedError("step 5")


if __name__ == "__main__":
    from worker.db import connect
    with connect() as c:
        print(run_backtest(c))
