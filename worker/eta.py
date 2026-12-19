"""Segment travel-time data (step 4) and the ETA engine (step 5). METHODOLOGY §5.
Shared by the API and the back-test (DECISIONS D12): never re-implement this maths elsewhere."""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from datetime import date
from typing import Literal

import numpy as np
import pandas as pd
import psycopg

from worker.config import settings
from worker.db import read_df, truncate
from worker.timeutil import day_type, hour_of_day, service_date

Confidence = Literal["high", "medium", "low"]
log = logging.getLogger(__name__)

# standard normal CDF on a grid (no scipy in the stack); np.interp clamps beyond ±6 to 0 / 1
_Z = np.linspace(-6, 6, 12001)
_PHI = 0.5 * (1 + np.array([math.erf(z / math.sqrt(2)) for z in _Z]))
RHO_MAX = 0.9


def phi(z: np.ndarray) -> np.ndarray:
    return np.interp(z, _Z, _PHI)


def estimate_rho(obs: pd.DataFrame) -> float:
    """METHODOLOGY §5: mean Spearman correlation of a trip's percentile ranks (ranked within each
    segment-hour pool) on consecutive segments, over segment pairs with >= MIN_SEGMENT_N trips; clipped to [0, 0.9].
    obs columns: route_id, from_seq, hour_of_day, day_type, travel_s, trip_id, service_date."""
    if obs.empty:
        return 0.0
    o = obs.assign(r=obs.groupby(["route_id", "from_seq", "hour_of_day", "day_type"])["travel_s"].rank(pct=True))
    o = o[["route_id", "trip_id", "service_date", "from_seq", "r"]]
    pairs = o.merge(o.assign(from_seq=o["from_seq"] - 1), on=["route_id", "trip_id", "service_date", "from_seq"],
                    suffixes=("", "_next"))
    g = pairs.groupby(["route_id", "from_seq"])
    corr = g.apply(lambda x: x["r"].corr(x["r_next"]) if len(x) >= settings.MIN_SEGMENT_N else np.nan,
                   include_groups=False).dropna()
    return float(np.clip(corr.mean(), 0.0, RHO_MAX)) if len(corr) else 0.0


_Q = ("percentile_cont(0.1) WITHIN GROUP (ORDER BY {0}), percentile_cont(0.5) WITHIN GROUP (ORDER BY {0}), "
      "percentile_cont(0.9) WITHIN GROUP (ORDER BY {0})")


@dataclass
class EtaResult:
    p10_s: float
    p50_s: float
    p90_s: float
    confidence: Confidence
    fallback_level: int          # 0 segment-hour, 1 route pace for the hour, 2 route all-day pace
    ping_age_s: int

    @property
    def arriving(self) -> bool:
        """METHODOLOGY §5 step 7: ceil(p90/60) <= 1 shows as "arriving now" (0 / 0-1 min)."""
        return -int(-self.p90_s // 60) <= 1

    @property
    def eta_min(self) -> int:
        return 0 if self.arriving else round(self.p50_s / 60)

    @property
    def p10_min(self) -> int:
        return 0 if self.arriving else int(self.p10_s // 60)

    @property
    def p90_min(self) -> int:
        return 1 if self.arriving else -int(-self.p90_s // 60)   # ceil

    @property
    def text(self) -> str:
        return "arriving now" if self.arriving else f"about {self.eta_min} min ({self.p10_min}-{self.p90_min})"


def build_segment_obs(conn: psycopg.Connection) -> int:
    """stop_passages consecutive stops of the same trip -> segment_obs (step 4).
    One trip instance = (trip_id, service_date); hour and day type are those of the from-stop passage."""
    truncate(conn, "segment_obs")
    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO segment_obs (route_id, from_seq, from_stop, to_stop, service_date, hour_of_day, day_type,
                                     travel_s, trip_id)
            SELECT route_id, stop_sequence, stop_id, next_stop, service_date, hour_of_day, day_type,
                   EXTRACT(EPOCH FROM next_at - passed_at), trip_id
            FROM (
              SELECT *, lead(stop_sequence) OVER w AS next_seq, lead(stop_id) OVER w AS next_stop,
                     lead(passed_at) OVER w AS next_at
              FROM stop_passages
              WINDOW w AS (PARTITION BY trip_id, service_date ORDER BY stop_sequence)) x
            WHERE next_seq = stop_sequence + 1""")
        n = cur.rowcount
    conn.commit()
    return n


def build_segment_times(conn: psycopg.Connection) -> int:
    """segment_obs -> segment_times (p10/p50/p90 by hour and day type) and route_pace (s/m; hour -1 = all day)."""
    truncate(conn, "segment_times", "route_pace")
    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO segment_times (route_id, from_stop, to_stop, hour_of_day, day_type, n, p10, p50, p90)
            SELECT route_id, from_stop, to_stop, hour_of_day, day_type, count(*), """ + _Q.format("travel_s") + """
            FROM segment_obs GROUP BY 1, 2, 3, 4, 5""")
        n = cur.rowcount
        cur.execute("""
            WITH pace AS (
              SELECT o.route_id, o.hour_of_day, o.day_type, o.travel_s / (b.dist_m - a.dist_m) AS pace
              FROM segment_obs o
              JOIN route_stops a ON a.route_id = o.route_id AND a.stop_sequence = o.from_seq
              JOIN route_stops b ON b.route_id = o.route_id AND b.stop_sequence = o.from_seq + 1)
            INSERT INTO route_pace (route_id, hour_of_day, day_type, n, p10, p50, p90)
            SELECT route_id, h, day_type, count(*), """ + _Q.format("pace") + """
            FROM pace CROSS JOIN LATERAL (VALUES (hour_of_day), (-1)) AS hh(h)
            GROUP BY route_id, h, day_type""")
    conn.commit()
    return n


class EtaModel:
    """Pools of travel-time samples as numpy arrays, keyed (route_id, from_seq, hour, day_type)."""

    def __init__(self, stops: dict[str, tuple[np.ndarray, np.ndarray]], seg_pools: dict[tuple, np.ndarray],
                 pace_pools: dict[tuple, np.ndarray], seed: int | None = None, rho: float = 0.0):
        self.stops = stops            # route_id -> (stop_sequence ascending, dist_m)
        self.seg_pools = seg_pools    # (route_id, from_seq, hour, day_type) -> travel_s samples
        self.pace_pools = pace_pools  # (route_id, hour | -1, day_type) -> s/m samples
        self.rng = np.random.default_rng(settings.SIM_SEED if seed is None else seed)
        self.rho = rho                # Gaussian-copula correlation of segment times within a trip (D13)

    @classmethod
    def load(cls, conn: psycopg.Connection, exclude_date: date | None = None, seed: int | None = None) -> EtaModel:
        rs = read_df(conn, "SELECT route_id, stop_sequence, dist_m FROM route_stops ORDER BY route_id, stop_sequence")
        stops = {r: (g["stop_sequence"].to_numpy(np.int64), g["dist_m"].to_numpy(float))
                 for r, g in rs.groupby("route_id")}
        obs = read_df(conn, """
            SELECT o.route_id, o.from_seq, o.hour_of_day, o.day_type, o.travel_s, o.trip_id, o.service_date,
                   o.travel_s / NULLIF(b.dist_m - a.dist_m, 0) AS pace
            FROM segment_obs o
            JOIN route_stops a ON a.route_id = o.route_id AND a.stop_sequence = o.from_seq
            JOIN route_stops b ON b.route_id = o.route_id AND b.stop_sequence = o.from_seq + 1
            WHERE %(d)s::date IS NULL OR o.service_date <> %(d)s::date""", {"d": exclude_date})
        obs["travel_s"] = obs["travel_s"].astype(float)
        obs["pace"] = obs["pace"].astype(float)
        seg = {k: g.to_numpy() for k, g in obs.groupby(["route_id", "from_seq", "hour_of_day", "day_type"])["travel_s"]}
        pace = obs.dropna(subset=["pace"])
        pools = {k: g.to_numpy() for k, g in pace.groupby(["route_id", "hour_of_day", "day_type"])["pace"]}
        pools |= {(r, -1, dt): g.to_numpy() for (r, dt), g in pace.groupby(["route_id", "day_type"])["pace"]}
        rho = estimate_rho(obs)
        log.info("EtaModel: rho = %.3f (exclude_date=%s)", rho, exclude_date)
        return cls(stops, seg, pools, seed, rho)

    def _draw(self, route_id: str, from_seq: int, length_m: float, hour: int, dt: str,
              u: np.ndarray) -> tuple[np.ndarray | None, int]:
        """METHODOLOGY §5 steps 3-4: (the u-quantiles of one segment's pool, fallback level)."""
        pool = self.seg_pools.get((route_id, from_seq, hour, dt))
        if pool is not None and len(pool) >= settings.MIN_SEGMENT_N:
            return np.quantile(pool, u), 0
        pool = self.pace_pools.get((route_id, hour, dt))
        if pool is not None and len(pool) >= settings.MIN_SEGMENT_N:
            return np.quantile(pool, u) * length_m, 1
        pool = self.pace_pools.get((route_id, -1, dt))
        if pool is not None and len(pool):
            return np.quantile(pool, u) * length_m, 2
        return None, 2

    def predict(self, route_id: str, ping_ts: int, dist_m: float, stop_sequence: int, now: int,
                route_index: float | None) -> EtaResult | None:
        """METHODOLOGY §5 steps 1-7. None if the bus has passed the stop (within PASSED_STOP_M of it counts as passed). Guarantees p10 <= p50 <= p90.
        Also None when the route or stop is unknown, or the route has no samples at all for this day type."""
        if route_id not in self.stops:
            return None
        seq, d = self.stops[route_id]
        k = int(np.searchsorted(seq, stop_sequence))
        if k == len(seq) or seq[k] != stop_sequence or dist_m >= d[k] - settings.PASSED_STOP_M:
            return None
        j = max(int(np.searchsorted(d, dist_m, "right")) - 1, 0)  # bus before the first stop: whole first segment
        seg_len = d[j + 1] - d[j]
        f = min((d[j + 1] - dist_m) / seg_len, 1.0) if seg_len > 0 else 1.0
        hour, dt = hour_of_day(ping_ts), day_type(service_date(ping_ts))
        n = settings.ETA_RESAMPLES
        total, level = np.zeros(n), 0
        z_trip = self.rng.standard_normal(n)  # one shared factor per resample (Gaussian copula)
        for i in range(j, k):
            z = math.sqrt(self.rho) * z_trip + math.sqrt(1 - self.rho) * self.rng.standard_normal(n)
            draws, lvl = self._draw(route_id, int(seq[i]), float(d[i + 1] - d[i]), hour, dt, phi(z))
            if draws is None:
                return None
            total += draws * (f if i == j else 1.0)
            level = max(level, lvl)
        eta = np.clip(ping_ts + total - now, 0, None)
        p10, p50, p90 = (float(x) for x in np.percentile(eta, [10, 50, 90]))
        age = int(now - ping_ts)
        if age > 180 or level == 2 or (route_index is not None and route_index < 50):
            conf: Confidence = "low"
            p10, p90 = max(p10 - 0.25 * (p50 - p10), 0.0), p90 + 0.25 * (p90 - p50)
        elif age <= 60 and level == 0 and route_index is not None and route_index >= 75:
            conf = "high"
        else:
            conf = "medium"
        return EtaResult(p10, p50, p90, conf, level, age)
