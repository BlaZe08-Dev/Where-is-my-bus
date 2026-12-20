"""API contract tests (BUILD_PLAN step 6) on the two_days fixture, with "now" pinned to 09:00 IST on day 2.
two_days (not sim_day) so the back-test can really run, and because tests/api runs before tests/worker:
building sim_day here would let later clean_db tests wipe it before test_processor uses it."""
from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient

from api import deps, queries, schemas
from api.main import app
from worker.backtest import run_backtest
from worker.timeutil import ts_at

pytestmark = pytest.mark.slow
NOW = ts_at(date(2026, 12, 17), 9 * 3600)


@pytest.fixture(scope="module")
def client(two_days):
    run_backtest(two_days)
    deps.cache._d.clear()
    deps._model = None
    app.dependency_overrides[deps.get_conn] = lambda: two_days
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(queries, "_now", lambda: NOW)
        yield TestClient(app), two_days
    app.dependency_overrides.clear()
    deps.cache._d.clear()
    two_days.rollback()


def _get(c, url, model=None, status=200):
    r = c.get(url)
    assert r.status_code == status, (url, r.text)
    if model:
        model.model_validate(r.json())
    return r.json()


def test_every_endpoint_200_and_valid(client):
    c, conn = client
    stop_id, lat, lon = conn.execute("SELECT stop_id, stop_lat, stop_lon FROM gtfs_stops ORDER BY stop_id").fetchone()
    m = _get(c, "/api/meta", schemas.Meta)
    assert len(m["map_center"]) == 2
    routes = _get(c, "/api/routes", schemas.RoutesResponse)["routes"]
    assert len(routes) == 12 and all(r["n_headways"] > 0 for r in routes)
    rid = routes[0]["route_id"]
    d = _get(c, f"/api/routes/{rid}", schemas.RouteDetail)
    assert d["stops"] and d["shape"]["coordinates"] and d["vehicles"] and 1 <= len(d["summary_text"]) <= 4
    assert sum(b["count"] for b in d["headway_histogram"]["bins"]) == d["route"]["n_headways"]
    h = _get(c, f"/api/routes/{rid}/hourly", schemas.RouteHourly)
    assert all(6 <= x["hour"] <= 21 for x in h["day_types"]["weekday"]) and h["day_types"]["weekday"]
    assert _get(c, f"/api/stops?q={stop_id}", schemas.StopSearch)["stops"][0]["stop_id"] == stop_id
    assert len(_get(c, "/api/stops?q=a", schemas.StopSearch)["stops"]) <= 20
    _get(c, f"/api/stops/nearby?lat={lat}&lon={lon}", schemas.NearbyStops)
    _get(c, f"/api/stops/{stop_id}/eta", schemas.StopEta)
    fh = _get(c, "/api/feed/health", schemas.FeedHealth)
    assert len(fh["checks"]) == 6 and fh["series"] and fh["totals"]["n_fetches"] > 0
    bt = _get(c, "/api/backtest", schemas.Backtest)
    assert bt["holdout_date"] == "2026-12-17" and [x["horizon_min"] for x in bt["horizons"]] == [5, 10, 15]


def test_routes_sort_and_min_samples(client):
    c, _ = client
    rs = _get(c, "/api/routes?sort=ewt_s&order=desc")["routes"]
    ewt = [r["ewt_s"] for r in rs if r["ewt_s"] is not None]
    assert ewt == sorted(ewt, reverse=True)
    ri = [r["reliability_index"] for r in _get(c, "/api/routes")["routes"]]
    assert ri == sorted(ri)
    cut = sorted(r["n_headways"] for r in rs)[6]
    kept = _get(c, f"/api/routes?min_samples={cut}")["routes"]
    assert kept and all(r["n_headways"] >= cut for r in kept) and len(kept) < len(rs)
    _get(c, "/api/routes?sort=nope", status=422)


def test_not_found(client):
    c, conn = client
    assert _get(c, "/api/routes/NOPE", status=404) == {"detail": "route not found"}
    _get(c, "/api/routes/NOPE/hourly", status=404)
    _get(c, "/api/stops/NOPE/eta", status=404)
    deps.cache._d.pop("backtest", None)
    conn.execute("DELETE FROM backtest_summary")  # rolled back below
    try:
        assert _get(c, "/api/backtest", status=404) == {"detail": "backtest not run"}
    finally:
        conn.rollback()


def test_eta_invariant(client):
    c, conn = client
    stops = [r[0] for r in conn.execute("SELECT DISTINCT stop_id FROM route_stops WHERE stop_sequence > 5 "
                                        "ORDER BY stop_id LIMIT 30").fetchall()]
    n = 0
    for s in stops:
        arr = _get(c, f"/api/stops/{s}/eta", schemas.StopEta)["arrivals"]
        assert len(arr) <= 8 and [a["eta_min"] for a in arr] == sorted(a["eta_min"] for a in arr)
        for a in arr:
            assert a["p10_min"] <= a["eta_min"] <= a["p90_min"] and a["eta_min"] <= 60
            if a["p90_min"] <= 1:
                assert (a["eta_min"], a["p10_min"], a["p90_min"], a["text"]) == (0, 0, 1, "arriving now")
            else:
                assert a["text"] == f"about {a['eta_min']} min ({a['p10_min']}-{a['p90_min']})"
        n += len(arr)
    assert n > 0


def test_health_status_thresholds(client):
    c, _ = client
    for chk in _get(c, "/api/feed/health")["checks"]:
        assert chk["status"] == queries.health_status(chk["key"], chk["value"])
        assert chk["threshold_text"] == queries._threshold_text(chk["key"], chk["unit"])
    assert queries.health_status("freshness", 30.0) == "ok"
    assert queries.health_status("freshness", 30.1) == "warn"
    assert queries.health_status("freshness", 90.1) == "bad"
    assert queries._threshold_text("duplicate_ratio", "ratio") == "OK under 2%, warning under 10%"
    assert queries._threshold_text("freshness", "s") == "OK under 30 s, warning under 90 s"


def test_nearby(client):
    c, conn = client
    lat, lon = conn.execute("SELECT stop_lat, stop_lon FROM gtfs_stops ORDER BY stop_id").fetchone()
    res = _get(c, f"/api/stops/nearby?lat={lat}&lon={lon}&radius_m=3000", schemas.NearbyStops)
    d = [s["distance_m"] for s in res["stops"]]
    assert res["stops"] and d == sorted(d) and d[0] == 0 and len(d) <= 15
    assert all(len(s["next"]) <= 2 for s in res["stops"]) and any(s["next"] for s in res["stops"])
    far = _get(c, "/api/stops/nearby?lat=0&lon=0", schemas.NearbyStops)
    assert far == {"center": {"lat": 0.0, "lon": 0.0}, "stops": []}
    _get(c, f"/api/stops/nearby?lat={lat}&lon={lon}&radius_m=5000", status=422)


def test_route_detail_nan_trip_id(client, monkeypatch):
    import pandas as pd

    from api import queries

    c, _ = client
    route_id = _get(c, "/api/routes")["routes"][1]["route_id"]
    now = queries._now()
    monkeypatch.setattr(
        queries,
        "_live_pings",
        lambda _conn, _routes, _now: pd.DataFrame([{
            "vehicle_id": "V_NULL_TRIP",
            "route_id": route_id,
            "trip_id": float("nan"),
            "lat": 28.6139,
            "lon": 77.209,
            "ping_ts": now - 10,
        }]),
    )
    res = _get(c, f"/api/routes/{route_id}", schemas.RouteDetail)
    assert res["vehicles"][0]["trip_key"] == f"{route_id}:V_NULL_TRIP"
