"""FastAPI app. Thin: routing, caching, CORS. SQL in queries.py, models in schemas.py. Contract: docs/API.md.

"""
from __future__ import annotations

from pathlib import Path
from typing import Literal

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from psycopg_pool import PoolTimeout

from api import me, queries
from api.deps import cache, get_conn, get_eta_model, pool
from api.schemas import (
    Backtest,
    FeedHealth,
    Meta,
    NearbyStops,
    RouteDetail,
    RouteHourly,
    RoutesResponse,
    StopEta,
    StopSearch,
)

app = FastAPI(title="BusTruth API", version="0.1.0")
app.include_router(me.router)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"], allow_methods=["GET", "POST", "DELETE"], allow_headers=["*"])


@app.get("/api/health")
def health() -> dict:
    return {"ok": True}


@app.get("/api/meta", response_model=Meta)
def meta() -> dict:
    try:
        with pool().connection(timeout=5) as conn:
            return queries.meta(conn)
    except (psycopg.OperationalError, PoolTimeout):
        raise HTTPException(503, "Database unavailable. Try again in a moment.") from None


def _cached(key: str, fn):
    """30 s TTL for heavy reads (api/CLAUDE.md). None (not found) is not cached."""
    hit = cache.get(key)
    if hit is None:
        hit = fn()
        if hit is not None:
            cache.set(key, hit)
    return hit


def _found(value, what: str):
    if value is None:
        raise HTTPException(404, f"{what} not found")
    return value


@app.get("/api/routes", response_model=RoutesResponse)
def routes(sort: Literal["reliability_index", "ewt_s", "ghost_rate", "route_id"] = "reliability_index",
           order: Literal["asc", "desc"] = "asc", min_samples: int = Query(0, ge=0),
           conn: psycopg.Connection = Depends(get_conn)) -> dict:
    return _cached(f"routes:{sort}:{order}:{min_samples}", lambda: queries.routes(conn, sort, order, min_samples))


@app.get("/api/routes/{route_id}", response_model=RouteDetail)
def route_detail(route_id: str, conn: psycopg.Connection = Depends(get_conn)) -> dict:
    return _found(_cached(f"route:{route_id}", lambda: queries.route_detail(conn, route_id)), "route")


@app.get("/api/routes/{route_id}/hourly", response_model=RouteHourly)
def route_hourly(route_id: str, conn: psycopg.Connection = Depends(get_conn)) -> dict:
    return _found(_cached(f"hourly:{route_id}", lambda: queries.route_hourly(conn, route_id)), "route")


@app.get("/api/stops", response_model=StopSearch)
def search_stops(q: str = Query(..., min_length=1, max_length=100),
                 conn: psycopg.Connection = Depends(get_conn)) -> dict:
    return queries.search_stops(conn, q.strip())


@app.get("/api/stops/nearby", response_model=NearbyStops)
def nearby_stops(lat: float, lon: float, radius_m: int = Query(800, ge=1, le=3000),
                 conn: psycopg.Connection = Depends(get_conn)) -> dict:
    return queries.nearby_stops(conn, lat, lon, radius_m, get_eta_model(conn))


@app.get("/api/stops/{stop_id}/eta", response_model=StopEta)
def stop_eta(stop_id: str, conn: psycopg.Connection = Depends(get_conn)) -> dict:
    return _found(queries.stop_eta(conn, stop_id, get_eta_model(conn)), "stop")


@app.get("/api/feed/health", response_model=FeedHealth)
def feed_health(conn: psycopg.Connection = Depends(get_conn)) -> dict:
    return _cached("feed_health", lambda: queries.feed_health(conn))


@app.get("/api/backtest", response_model=Backtest)
def backtest(conn: psycopg.Connection = Depends(get_conn)) -> dict:
    res = _cached("backtest", lambda: queries.backtest(conn))
    if res is None:
        raise HTTPException(404, "backtest not run")
    return res


# Single-service deploy (Dockerfile.render): serve the built web app with an SPA fallback. API routes win (registered above).
_DIST = Path(__file__).resolve().parent.parent / "web" / "dist"
if _DIST.is_dir():
    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        if path.startswith("api/"):
            raise HTTPException(404, "not found")
        f = (_DIST / path).resolve()
        return FileResponse(f if f.is_file() and f.is_relative_to(_DIST) else _DIST / "index.html")
