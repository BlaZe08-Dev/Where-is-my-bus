"""Parse -> dedupe by header timestamp -> clean -> store. Spec: METHODOLOGY §1 (step 3)."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

import psycopg
from google.protobuf.message import DecodeError
from google.transit import gtfs_realtime_pb2

from worker.config import settings
from worker.db import copy_rows
from worker.feed_source import FeedSource
from worker.geo import in_bbox

log = logging.getLogger(__name__)


@dataclass
class PollerState:
    prev_feed_ts: int | None = None


@dataclass
class EntityRow:
    ping_ts: int | None
    vehicle_id: str | None
    trip_id: str | None        # '' from the feed becomes None
    route_id: str | None
    lat: float | None
    lon: float | None


@dataclass
class CleanResult:
    kept: list[EntityRow] = field(default_factory=list)
    n_stale: int = 0
    n_invalid: int = 0
    n_missing_trip: int = 0


def parse_feed(content: bytes) -> tuple[int, list[EntityRow]]:
    """FeedMessage bytes -> (header.timestamp, rows). Only entities with a `vehicle` field."""
    feed = gtfs_realtime_pb2.FeedMessage()
    feed.ParseFromString(content)
    rows = []
    for e in feed.entity:
        if not e.HasField("vehicle"):
            continue
        v = e.vehicle
        has_pos = v.HasField("position")
        rows.append(EntityRow(
            ping_ts=v.timestamp if v.HasField("timestamp") else None,
            vehicle_id=v.vehicle.id or None,
            trip_id=v.trip.trip_id or None,
            route_id=v.trip.route_id or None,
            lat=v.position.latitude if has_pos else None,
            lon=v.position.longitude if has_pos else None,
        ))
    return int(feed.header.timestamp), rows


def clean_entities(feed_ts: int, rows: list[EntityRow]) -> CleanResult:
    """Drop invalid (no vehicle id, lat/lon 0, outside CITY_BBOX) and stale (feed_ts - ping_ts > STALE_S).
    Missing ping_ts takes feed_ts. Count missing trip ids among kept rows."""
    out = CleanResult()
    for r in rows:
        if not r.vehicle_id or not r.lat or not r.lon or not in_bbox(r.lat, r.lon):
            out.n_invalid += 1
            continue
        if r.ping_ts is None:
            r.ping_ts = feed_ts
        if feed_ts - r.ping_ts > settings.STALE_S:
            out.n_stale += 1
            continue
        out.kept.append(r)
        out.n_missing_trip += r.trip_id is None
    return out


_FETCH_COLS = ("fetched_at", "feed_ts", "n_entities", "is_duplicate", "http_status", "latency_ms", "source",
               "n_kept", "n_stale", "n_invalid", "n_dup_ping", "n_missing_trip")


def ingest_fetch(conn: psycopg.Connection, source: FeedSource, state: PollerState, at_ts: int | None = None) -> dict:
    """One fetch -> exactly one feed_fetches row (even on failure). Duplicate header ts -> is_duplicate, no pings.
    Pings go through a temp table + COPY, then INSERT ... ON CONFLICT (vehicle_id, ping_ts) DO NOTHING;
    n_dup_ping = staged - inserted. A ping with trip_id but no route_id takes route_id from gtfs_trips. Commits. Returns the feed_fetches row as a dict."""
    r = source.fetch(at_ts)
    row = dict(fetched_at=r.fetched_at, feed_ts=None, n_entities=0, is_duplicate=False, http_status=r.http_status,
               latency_ms=r.latency_ms, source=r.source, n_kept=0, n_stale=0, n_invalid=0, n_dup_ping=0,
               n_missing_trip=0)
    try:
        feed_ts, rows = parse_feed(r.content) if r.content is not None else (None, [])
    except DecodeError:
        log.warning("undecodable feed from %s (%d bytes)", r.source, len(r.content))
        feed_ts, rows = None, []
    if r.error:
        log.warning("fetch failed: %s (http %s)", r.error, r.http_status)
    row.update(feed_ts=feed_ts or None, n_entities=len(rows))
    with conn.cursor() as cur:
        if feed_ts and feed_ts == state.prev_feed_ts:
            row["is_duplicate"] = True
        elif feed_ts:
            state.prev_feed_ts = feed_ts
            c = clean_entities(feed_ts, rows)
            cur.execute("""CREATE TEMP TABLE IF NOT EXISTS stage_pings (
                feed_ts BIGINT, ping_ts BIGINT, vehicle_id TEXT, trip_id TEXT, route_id TEXT,
                lat DOUBLE PRECISION, lon DOUBLE PRECISION) ON COMMIT DELETE ROWS""")
            staged = copy_rows(conn, "stage_pings", ["feed_ts", "ping_ts", "vehicle_id", "trip_id", "route_id",
                                                     "lat", "lon"],
                               ((feed_ts, k.ping_ts, k.vehicle_id, k.trip_id, k.route_id, k.lat, k.lon)
                                for k in c.kept))
            cur.execute("""
                INSERT INTO raw_pings (feed_ts, ping_ts, vehicle_id, trip_id, route_id, lat, lon, geom)
                SELECT to_timestamp(s.feed_ts), to_timestamp(s.ping_ts), s.vehicle_id, s.trip_id,
                       COALESCE(s.route_id, t.route_id), s.lat, s.lon,
                       ST_SetSRID(ST_MakePoint(s.lon, s.lat), 4326)::geography
                FROM stage_pings s LEFT JOIN gtfs_trips t ON s.route_id IS NULL AND t.trip_id = s.trip_id
                ON CONFLICT (vehicle_id, ping_ts) DO NOTHING""")
            row.update(n_kept=len(c.kept), n_stale=c.n_stale, n_invalid=c.n_invalid,
                       n_dup_ping=staged - cur.rowcount, n_missing_trip=c.n_missing_trip)
        cur.execute(
            f"INSERT INTO feed_fetches ({', '.join(_FETCH_COLS)}) "
            "VALUES (to_timestamp(%s), to_timestamp(%s), %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            [row[k] for k in _FETCH_COLS])
    conn.commit()
    return row


def prune_raw_pings(conn: psycopg.Connection, retention_days: int) -> int:
    """Delete raw_pings older than retention, and feed_fetches with the same cutoff in the same transaction
    (orphaned fetches would read as "feed up, no buses" in ghost windows). Returns raw_pings deleted."""
    with conn.cursor() as cur:
        cur.execute("DELETE FROM raw_pings WHERE ping_ts < now() - make_interval(days => %s)", (retention_days,))
        n = cur.rowcount
        cur.execute("DELETE FROM feed_fetches WHERE fetched_at < now() - make_interval(days => %s)", (retention_days,))
    conn.commit()
    return n
