"""Parse -> dedupe by header timestamp -> clean -> store. Spec: METHODOLOGY §1 (step 3)."""
from __future__ import annotations

from dataclasses import dataclass, field

import psycopg

from worker.feed_source import FeedSource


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
    raise NotImplementedError("step 3")


def clean_entities(feed_ts: int, rows: list[EntityRow]) -> CleanResult:
    """Drop invalid (no vehicle id, lat/lon 0, outside CITY_BBOX) and stale (feed_ts - ping_ts > STALE_S).
    Missing ping_ts takes feed_ts. Count missing trip ids among kept rows."""
    raise NotImplementedError("step 3")


def ingest_fetch(conn: psycopg.Connection, source: FeedSource, state: PollerState, at_ts: int | None = None) -> dict:
    """One fetch -> exactly one feed_fetches row (even on failure). Duplicate header ts -> is_duplicate, no pings.
    Pings go through a temp table + COPY, then INSERT ... ON CONFLICT (vehicle_id, ping_ts) DO NOTHING;
    n_dup_ping = staged - inserted. Commits. Returns the feed_fetches row as a dict."""
    raise NotImplementedError("step 3")


def prune_raw_pings(conn: psycopg.Connection, retention_days: int) -> int:
    """Delete raw_pings older than retention. Returns rows deleted."""
    raise NotImplementedError("step 3")
