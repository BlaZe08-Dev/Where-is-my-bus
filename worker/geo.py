"""Projection maths (DECISIONS D3): equirectangular metres around CITY_CENTER + shapely projection."""
from __future__ import annotations

import math

import numpy as np
import shapely
from shapely.geometry import LineString

from worker.config import settings

EARTH_R = 6_371_008.8
_LAT0, _LON0 = settings.CITY_CENTER
_KX = math.radians(1) * EARTH_R * math.cos(math.radians(_LAT0))  # metres per degree lon
_KY = math.radians(1) * EARTH_R                                   # metres per degree lat


def to_xy(lat, lon):
    """lat/lon (scalars or arrays) -> local x, y metres."""
    lat = np.asarray(lat, dtype=float)
    lon = np.asarray(lon, dtype=float)
    return (lon - _LON0) * _KX, (lat - _LAT0) * _KY


def to_latlon(x, y):
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    return y / _KY + _LAT0, x / _KX + _LON0


def shape_line(lats, lons) -> LineString:
    """Route shape as a LineString in local metres."""
    x, y = to_xy(lats, lons)
    return LineString(np.column_stack([x, y]))


def project(line: LineString, xs, ys) -> tuple[np.ndarray, np.ndarray]:
    """Vectorised: distance along `line` and perpendicular distance to it, both in metres."""
    pts = shapely.points(np.asarray(xs, float), np.asarray(ys, float))
    dist = shapely.line_locate_point(line, pts)
    off = shapely.distance(line, pts)
    return np.asarray(dist, float), np.asarray(off, float)


def point_at(line: LineString, dist_m):
    """Inverse of project: x, y arrays at the given distances along the line."""
    pts = shapely.line_interpolate_point(line, np.asarray(dist_m, float))
    return shapely.get_x(pts), shapely.get_y(pts)


def in_bbox(lat, lon) -> np.ndarray:
    min_lat, min_lon, max_lat, max_lon = settings.CITY_BBOX
    lat = np.asarray(lat, float)
    lon = np.asarray(lon, float)
    return (lat >= min_lat) & (lat <= max_lat) & (lon >= min_lon) & (lon <= max_lon)
