"""METHODOLOGY §3-4. The pure formulas below are implemented and are the spec in code; the builders are step 4."""
from __future__ import annotations

import numpy as np
import psycopg


def avg_wait(headways_s) -> float:
    """Mean wait of a randomly arriving passenger: E[h^2] / (2 E[h]). Seconds."""
    h = np.asarray(headways_s, dtype=float)
    if h.size == 0 or h.mean() <= 0:
        return float("nan")
    return float((h ** 2).mean() / (2 * h.mean()))


def ewt(observed_s, scheduled_s) -> float:
    """Excess wait time = avg_wait(observed) - avg_wait(scheduled). May be negative."""
    return avg_wait(observed_s) - avg_wait(scheduled_s)


def _clip01(x: float) -> float:
    return float(min(1.0, max(0.0, x)))


def reliability_index(ewt_s: float, sched_headway_s: float, ghost_rate: float, ping_gap_p90_s: float) -> float:
    """METHODOLOGY §4, verbatim:
        P_ewt   = 50 * clip(ewt_s / sched_headway_s, 0, 1)
        P_ghost = 30 * clip(ghost_rate / 0.5, 0, 1)
        P_gap   = 20 * clip((ping_gap_p90_s - 30) / 150, 0, 1)
        index   = clip(100 - P_ewt - P_ghost - P_gap, 0, 100)
    NaN inputs count as 0 penalty for that term (missing data must not fake a bad score)."""
    def z(v: float) -> float:
        return 0.0 if v is None or np.isnan(v) else float(v)

    p_ewt = 50 * _clip01(z(ewt_s) / sched_headway_s) if sched_headway_s and sched_headway_s > 0 else 0.0
    p_ghost = 30 * _clip01(z(ghost_rate) / 0.5)
    p_gap = 20 * _clip01((z(ping_gap_p90_s) - 30) / 150) if not (ping_gap_p90_s is None or np.isnan(ping_gap_p90_s)) else 0.0
    return round(float(min(100.0, max(0.0, 100 - p_ewt - p_ghost - p_gap))), 1)


def label(index: float | None) -> str | None:
    """Good >= 80, Fair 60-79, Poor < 60."""
    if index is None or np.isnan(index):
        return None
    return "Good" if index >= 80 else "Fair" if index >= 60 else "Poor"


# ---------------------------------------------------------------- builders (step 4)

def build_ghost_windows(conn: psycopg.Connection) -> int:
    raise NotImplementedError("step 4")


def build_route_metrics(conn: psycopg.Connection) -> int:
    raise NotImplementedError("step 4")


def build_route_summary(conn: psycopg.Connection) -> int:
    raise NotImplementedError("step 4")


def build_feed_hourly(conn: psycopg.Connection) -> int:
    raise NotImplementedError("step 4")
