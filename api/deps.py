"""DB pool and the shared, cached EtaModel (DECISIONS D12)."""
from __future__ import annotations

import threading
import time
from collections.abc import Iterator

import psycopg
from psycopg_pool import ConnectionPool

from worker.config import settings

_pool: ConnectionPool | None = None


def pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        _pool = ConnectionPool(settings.DATABASE_URL, min_size=1, max_size=8, open=True,
                              check=ConnectionPool.check_connection)
    return _pool


def get_conn() -> Iterator[psycopg.Connection]:
    with pool().connection() as conn:
        yield conn


class TTLCache:
    """30 s in-memory cache for heavy read endpoints. No Redis."""

    def __init__(self, ttl_s: int = 30):
        self.ttl_s = ttl_s
        self._d: dict[str, tuple[float, object]] = {}

    def get(self, key: str):
        hit = self._d.get(key)
        if hit and time.time() - hit[0] < self.ttl_s:
            return hit[1]
        return None

    def set(self, key: str, value) -> None:
        self._d[key] = (time.time(), value)


cache = TTLCache()


_model = None
_model_built_at: str | None = None
_model_checked = 0.0
_model_lock = threading.Lock()


def get_eta_model(conn: psycopg.Connection):
    """Load worker.eta.EtaModel once; reload when meta.built_at changes (checked at most every 60 s)."""
    global _model, _model_built_at, _model_checked
    from worker.db import get_meta
    from worker.eta import EtaModel

    with _model_lock:
        if _model is None or time.time() - _model_checked >= 60:
            _model_checked = time.time()
            built = get_meta(conn, "built_at")
            if _model is None or built != _model_built_at:
                _model, _model_built_at = EtaModel.load(conn), built
        return _model
