"""FastAPI app. Thin: routing, caching, CORS. SQL in queries.py, models in schemas.py. Contract: docs/API.md.

Step 1 ships /api/health and /api/meta; step 6 adds the rest.
"""
from __future__ import annotations

import psycopg
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api import queries
from api.deps import get_conn
from api.schemas import Meta

app = FastAPI(title="BusTruth API", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"], allow_methods=["GET"], allow_headers=["*"])


@app.get("/api/health")
def health() -> dict:
    return {"ok": True}


@app.get("/api/meta", response_model=Meta)
def meta(conn: psycopg.Connection = Depends(get_conn)) -> dict:
    return queries.meta(conn)


# step 6:
# GET /api/routes                      -> RoutesResponse
# GET /api/routes/{route_id}           -> RouteDetail
# GET /api/routes/{route_id}/hourly    -> RouteHourly
# GET /api/stops?q=                    -> StopSearch
# GET /api/stops/{stop_id}/eta         -> StopEta
# GET /api/feed/health                 -> FeedHealth
# GET /api/backtest                    -> Backtest
