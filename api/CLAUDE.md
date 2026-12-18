# api/ — FastAPI rules

- `docs/API.md` is the contract. Field names and types must match it exactly; the
  frontend's `web/src/types.ts` mirrors it. Change all three together or not at all.
- Pydantic models in `schemas.py`, one per response; every endpoint declares `response_model`.
- SQL lives in `queries.py` as functions that take a connection. `main.py` stays thin.
  Use psycopg 3 with a `psycopg_pool.ConnectionPool` (`deps.py`).
- "Now" is `time.time()` in both modes: the simulator serves live data on the wall clock.
- Timestamps go out as ISO-8601 in IST (`+05:30`) via `worker.timeutil.ist_iso`. Durations are
  numbers with `_s` / `_min` suffixes.
- `/api/meta` exposes `data_mode` and `feed_source`. Never hard-code "simulated" anywhere else.
- ETA uses `worker.eta.EtaModel`, the same code the back-test uses. Never re-implement
  the maths in the API. Load it once (`deps.get_eta_model`) and reload when `meta.built_at` changes.
- Cache `/api/routes*`, `/api/feed/health` and `/api/backtest` in memory for 30 s
  (a dict with a TTL is enough). No Redis.
- CORS allows `http://localhost:5173`.
- Health thresholds (`HEALTH_THRESHOLDS` in `queries.py`) are the ones written in API.md.
- Tests: `tests/api/` with FastAPI `TestClient` against the test database (see docs/TESTING.md §3).
