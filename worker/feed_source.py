"""Where GTFS-RT bytes come from. The poller is identical for every source (worker/CLAUDE.md)."""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Protocol

import httpx

from worker.config import settings


@dataclass
class FetchResult:
    content: bytes | None     # None when the request failed
    http_status: int          # 0 when there was no HTTP response (timeout, DNS, refused)
    latency_ms: int
    fetched_at: int           # unix seconds when the fetch happened (sim time in backfill)
    source: str               # 'sim' | 'otd'
    error: str | None = None


class FeedSource(Protocol):
    source: str

    def fetch(self, at_ts: int | None = None) -> FetchResult: ...


class HttpFeedSource:
    """Fetches a VehiclePositions.pb URL. Used for both the sim server and the real OTD feed."""

    def __init__(self, url: str, source: str, timeout_s: int | None = None):
        self.url = url
        self.source = source
        self._client = httpx.Client(timeout=timeout_s or settings.FETCH_TIMEOUT_S)

    def fetch(self, at_ts: int | None = None) -> FetchResult:
        started = time.time()
        try:
            r = self._client.get(self.url)
            latency = int((time.time() - started) * 1000)
            ok = r.status_code == 200
            return FetchResult(r.content if ok else None, r.status_code, latency, int(started), self.source,
                               None if ok else f"http {r.status_code}")
        except httpx.HTTPError as e:  # never raise into the loop (acceptance 1)
            latency = int((time.time() - started) * 1000)
            return FetchResult(None, 0, latency, int(started), self.source, type(e).__name__)

    def __repr__(self) -> str:  # never print the key
        return f"HttpFeedSource(source={self.source!r}, url={self.url.split('?')[0]!r})"
