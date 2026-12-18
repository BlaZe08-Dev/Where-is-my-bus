"""Segment travel-time data (step 4) and the ETA engine (step 5). METHODOLOGY §5.
Shared by the API and the back-test (DECISIONS D12): never re-implement this maths elsewhere."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal

import psycopg

from worker.db import truncate

Confidence = Literal["high", "medium", "low"]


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

    @classmethod
    def load(cls, conn: psycopg.Connection, exclude_date: date | None = None, seed: int | None = None) -> EtaModel:
        raise NotImplementedError("step 5")

    def predict(self, route_id: str, ping_ts: int, dist_m: float, stop_sequence: int, now: int,
                route_index: float | None) -> EtaResult | None:
        """METHODOLOGY §5 steps 1-7. None if the bus has already passed the stop. Guarantees p10 <= p50 <= p90."""
        raise NotImplementedError("step 5")
