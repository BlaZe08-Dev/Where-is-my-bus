"""Segment travel-time data (step 4) and the ETA engine (step 5). METHODOLOGY §5.
Shared by the API and the back-test (DECISIONS D12): never re-implement this maths elsewhere."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal

import psycopg

Confidence = Literal["high", "medium", "low"]


@dataclass
class EtaResult:
    p10_s: float
    p50_s: float
    p90_s: float
    confidence: Confidence
    fallback_level: int          # 0 segment-hour, 1 route pace for the hour, 2 route all-day pace
    ping_age_s: int

    @property
    def eta_min(self) -> int:
        return round(self.p50_s / 60)

    @property
    def p10_min(self) -> int:
        return int(self.p10_s // 60)

    @property
    def p90_min(self) -> int:
        return -int(-self.p90_s // 60)   # ceil

    @property
    def text(self) -> str:
        return f"about {self.eta_min} min ({self.p10_min}-{self.p90_min})"


def build_segment_obs(conn: psycopg.Connection) -> int:
    """stop_passages consecutive stops of the same trip -> segment_obs (step 4)."""
    raise NotImplementedError("step 4")


def build_segment_times(conn: psycopg.Connection) -> int:
    """segment_obs -> segment_times (p10/p50/p90 by hour and day type) and route_pace (s/m; hour -1 = all day)."""
    raise NotImplementedError("step 4")


class EtaModel:
    """Pools of travel-time samples as numpy arrays, keyed (route_id, from_seq, hour, day_type)."""

    @classmethod
    def load(cls, conn: psycopg.Connection, exclude_date: date | None = None, seed: int | None = None) -> EtaModel:
        raise NotImplementedError("step 5")

    def predict(self, route_id: str, ping_ts: int, dist_m: float, stop_sequence: int, now: int,
                route_index: float | None) -> EtaResult | None:
        """METHODOLOGY §5 steps 1-7. None if the bus has already passed the stop. Guarantees p10 <= p50 <= p90."""
        raise NotImplementedError("step 5")
