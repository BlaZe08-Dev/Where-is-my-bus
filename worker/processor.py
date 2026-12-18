"""Pings -> trip_pings -> stop_passages -> headways, then metrics + segment builders. METHODOLOGY §2 (step 4).

    python -m worker.processor          # run_all once
"""
from __future__ import annotations

import numpy as np
import psycopg


def interpolate_passages(t: np.ndarray, d: np.ndarray, stop_d: np.ndarray, max_gap_s: int
                         ) -> tuple[np.ndarray, np.ndarray]:
    """Pure function (METHODOLOGY §2.4). t: int64 ping times sorted; d: monotone distances; stop_d: stop distances.
    Returns (passed_at float array with NaN where skipped, gap_s array: >0 where skipped for a gap, else 0).
    Uses np.searchsorted(d, stop_d, 'left'); i == 0 or i == len(d) -> NaN (not observed)."""
    raise NotImplementedError("step 4")


def make_trip_keys(trip_id: np.ndarray, route_id: np.ndarray, vehicle_id: np.ndarray, t: np.ndarray,
                   raw_dist: np.ndarray, shape_len: np.ndarray) -> np.ndarray:
    """METHODOLOGY §2.3 fallback keys 'route:vehicle:run' for rows with NULL trip_id."""
    raise NotImplementedError("step 4")


def build_trip_pings(conn: psycopg.Connection) -> int:
    """raw_pings -> trip_pings (snap via geo.project, drop off-route, monotone dist). Returns rows written."""
    raise NotImplementedError("step 4")


def build_stop_passages(conn: psycopg.Connection) -> int:
    """trip_pings + route_stops -> stop_passages (method='interpolated') and passage_gaps."""
    raise NotImplementedError("step 4")


def build_headways(conn: psycopg.Connection) -> int:
    """stop_passages -> headways per (route, stop, service_date); drop < MIN_HEADWAY_S."""
    raise NotImplementedError("step 4")


def run_all(conn: psycopg.Connection) -> dict[str, float]:
    """The fixed order from ARCHITECTURE §3. Sets meta.built_at at the end. Returns timings per stage."""
    from worker import eta, metrics  # noqa: F401  (imported here to avoid cycles)
    raise NotImplementedError("step 4")


if __name__ == "__main__":
    from worker.db import connect
    with connect() as c:
        print(run_all(c))
