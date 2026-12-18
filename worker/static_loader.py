"""Static GTFS -> gtfs_* tables + route_shapes, route_stops, sched_headways (step 3). See DATA_MODEL.md."""
from __future__ import annotations

from pathlib import Path

import psycopg


def load_gtfs(conn: psycopg.Connection, zip_path: Path) -> dict[str, int]:
    """Load routes, stops, trips, stop_times, shapes, calendar as-is (gtfs_ prefix). Fill gtfs_stops.geom and
    gtfs_stop_times.departure_s. Then build the derived static tables. Returns row counts per table."""
    raise NotImplementedError("step 3")


def build_route_geometry(conn: psycopg.Connection) -> None:
    """route_shapes (longest shape per route, length_m, geom) and route_stops (stop order + dist_m along shape
    via geo.project). dist_m must be strictly increasing per route."""
    raise NotImplementedError("step 3")


def build_sched_headways(conn: psycopg.Connection) -> None:
    """Scheduled gaps per (route, stop, day_type) from gtfs_stop_times + gtfs_calendar.
    Used ONLY for the EWT baseline and ghost expectation (METHODOLOGY §0)."""
    raise NotImplementedError("step 3")
