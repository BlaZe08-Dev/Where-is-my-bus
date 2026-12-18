"""Static GTFS -> gtfs_* tables + route_shapes, route_stops, sched_headways (step 3). See DATA_MODEL.md."""
from __future__ import annotations

import logging
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import psycopg
from shapely.ops import substring

from worker import geo
from worker.db import copy_rows, read_df, truncate
from worker.timeutil import gtfs_time_to_s

log = logging.getLogger(__name__)

GTFS_COLUMNS = {
    "routes": ["route_id", "agency_id", "route_short_name", "route_long_name", "route_type"],
    "stops": ["stop_id", "stop_name", "stop_lat", "stop_lon"],
    "trips": ["trip_id", "route_id", "service_id", "shape_id", "direction_id"],
    "stop_times": ["trip_id", "stop_sequence", "stop_id", "arrival_time", "departure_time"],
    "shapes": ["shape_id", "shape_pt_sequence", "shape_pt_lat", "shape_pt_lon"],
    "calendar": ["service_id", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
                 "start_date", "end_date"],
}
DERIVED = ("route_shapes", "route_stops", "sched_headways")


def _rows(df: pd.DataFrame):
    """DataFrame rows with NaN -> None, for COPY."""
    return df.astype(object).where(df.notna(), None).itertuples(index=False, name=None)


def load_gtfs(conn: psycopg.Connection, zip_path: Path) -> dict[str, int]:
    """Load routes, stops, trips, stop_times, shapes, calendar as-is (gtfs_ prefix). Fill gtfs_stops.geom and
    gtfs_stop_times.departure_s. Then build the derived static tables. Returns row counts per table."""
    counts: dict[str, int] = {}
    truncate(conn, *(f"gtfs_{t}" for t in GTFS_COLUMNS), *DERIVED)
    with zipfile.ZipFile(zip_path) as zf:
        for name, cols in GTFS_COLUMNS.items():
            df = pd.read_csv(zf.open(f"{name}.txt"), dtype=str, keep_default_na=False).replace("", None)
            df = df.reindex(columns=cols)  # optional columns missing from a feed become NULL
            if name == "stop_times":
                df["departure_s"] = [gtfs_time_to_s(t) if t else None
                                     for t in df.departure_time.fillna(df.arrival_time)]
                cols = [*cols, "departure_s"]
            counts[f"gtfs_{name}"] = copy_rows(conn, f"gtfs_{name}", cols, _rows(df))
    with conn.cursor() as cur:
        cur.execute("UPDATE gtfs_stops SET geom = ST_SetSRID(ST_MakePoint(stop_lon, stop_lat), 4326)::geography")
    build_route_geometry(conn)
    build_sched_headways(conn)
    with conn.cursor() as cur:
        for t in DERIVED:
            cur.execute(f"SELECT count(*) FROM {t}")
            counts[t] = cur.fetchone()[0]
    conn.commit()
    return counts


def build_route_geometry(conn: psycopg.Connection) -> None:
    """route_shapes (longest shape per route, length_m, geom) and route_stops (stop order + dist_m along shape
    via geo.project). dist_m must be strictly increasing per route."""
    shapes = read_df(conn, "SELECT shape_id, shape_pt_lat AS lat, shape_pt_lon AS lon FROM gtfs_shapes "
                           "ORDER BY shape_id, shape_pt_sequence")
    lines = {sid: geo.shape_line(g.lat.to_numpy(), g.lon.to_numpy()) for sid, g in shapes.groupby("shape_id")}
    pts = {sid: g for sid, g in shapes.groupby("shape_id")}
    trips = read_df(conn, """
        SELECT t.route_id, t.shape_id, t.trip_id, count(*) AS n_stops
        FROM gtfs_trips t JOIN gtfs_stop_times st USING (trip_id)
        WHERE t.shape_id IS NOT NULL GROUP BY 1, 2, 3""")
    stops = read_df(conn, "SELECT stop_id, stop_lat, stop_lon FROM gtfs_stops").set_index("stop_id")
    shape_rows, stop_rows = [], []
    for rid, g in trips.groupby("route_id", sort=True):
        g = g[g.shape_id.isin(lines.keys())]
        if g.empty:
            log.warning("route %s has no usable shape; skipped", rid)
            continue
        sid = max(g.shape_id.unique(), key=lambda s: lines[s].length)
        line = lines[sid]
        p = pts[sid]
        wkt = "SRID=4326;LINESTRING(" + ",".join(f"{lo} {la}" for la, lo in zip(p.lat, p.lon, strict=True)) + ")"
        shape_rows.append((rid, sid, line.length, wkt))
        # the stop pattern of the longest trip on that shape
        tid = g[g.shape_id == sid].sort_values(["n_stops", "trip_id"], ascending=[False, True]).trip_id.iloc[0]
        seq = read_df(conn, "SELECT stop_sequence, stop_id FROM gtfs_stop_times WHERE trip_id = %s "
                            "ORDER BY stop_sequence", (tid,))
        x, y = geo.to_xy(*stops.loc[seq.stop_id, ["stop_lat", "stop_lon"]].to_numpy().T)
        # project each stop onto the shape *after* the previous stop, so loops and doubling-back stay ordered
        dist, prev = [], -1.0
        for xi, yi in zip(x, y, strict=True):
            start = max(prev, 0.0)
            d = start + geo.project(substring(line, start, line.length), [xi], [yi])[0][0]
            prev = max(d, prev + 0.1)  # strictly increasing even for co-located stops
            dist.append(prev)
        stop_rows += [(rid, int(s), st, float(d)) for s, st, d in zip(seq.stop_sequence, seq.stop_id, dist,
                                                                       strict=True)]
    copy_rows(conn, "route_shapes", ["route_id", "shape_id", "length_m", "geom"], shape_rows)
    copy_rows(conn, "route_stops", ["route_id", "stop_sequence", "stop_id", "dist_m"], stop_rows)
    assert all(np.diff([r[3] for r in stop_rows if r[0] == rid]).min(initial=1) > 0
               for rid in {r[0] for r in stop_rows}), "route_stops.dist_m not strictly increasing"


def build_sched_headways(conn: psycopg.Connection) -> None:
    """Scheduled gaps per (route, stop, day_type) from gtfs_stop_times + gtfs_calendar.
    Used ONLY for the EWT baseline and ghost expectation (METHODOLOGY §0)."""
    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO sched_headways (route_id, stop_id, day_type, dep_s, headway_s)
            SELECT route_id, stop_id, day_type, dep_s, dep_s - prev
            FROM (
              SELECT route_id, stop_id, day_type, dep_s,
                     lag(dep_s) OVER (PARTITION BY route_id, stop_id, day_type ORDER BY dep_s) AS prev
              FROM (
                SELECT DISTINCT t.route_id, st.stop_id, dt.day_type, st.departure_s AS dep_s
                FROM gtfs_stop_times st
                JOIN gtfs_trips t USING (trip_id)
                JOIN gtfs_calendar c USING (service_id)
                CROSS JOIN LATERAL (VALUES
                  ('weekday', greatest(c.monday, c.tuesday, c.wednesday, c.thursday, c.friday)),
                  ('weekend', greatest(c.saturday, c.sunday))) AS dt(day_type, runs)
                WHERE dt.runs = 1 AND st.departure_s IS NOT NULL
              ) d
            ) h
            WHERE prev IS NOT NULL""")
