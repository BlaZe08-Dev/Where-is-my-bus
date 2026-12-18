# Architecture

## 1. Services (docker compose)

```mermaid
flowchart LR
  subgraph compose["docker compose"]
    SIM["sim :8090<br/>worker image<br/>python -m worker.simulate serve"]
    WORKER["worker<br/>worker image<br/>python -m worker.run"]
    DB[("db :5432<br/>postgis/postgis:16-3.4")]
    API["api :8000<br/>FastAPI"]
    WEB["web :5173<br/>Vite + React"]
  end
  OTD["Delhi OTD<br/>VehiclePositions.pb"]:::ext
  SIM -- ".pb over HTTP (sim mode)" --> WORKER
  OTD -. ".pb over HTTP (live mode)" .-> WORKER
  WORKER -- "COPY / SQL" --> DB
  API -- SQL --> DB
  WEB -- "/api (proxy)" --> API
  classDef ext stroke-dasharray: 4 3
```

| Service | Image | Command | Depends on |
|---|---|---|---|
| `db` | `postgis/postgis:16-3.4` | default; `db/schema.sql` mounted into `/docker-entrypoint-initdb.d/001_schema.sql` | |
| `sim` | `./worker` | `python -m worker.simulate serve --port 8090` | |
| `worker` | `./worker` | `python -m worker.run` | db (healthy), sim |
| `api` | `./api` | `uvicorn api.main:app --host 0.0.0.0 --port 8000` | db (healthy) |
| `web` | `./web` | `npm run dev -- --host` (Vite proxies `/api` → `api:8000`) | api |

One command: `docker compose up --build` → http://localhost:5173. In live mode the `sim`
service still runs but the worker ignores it.

## 2. Worker loop (`worker/run.py`)

```
on start:
  wait for db; init_schema (idempotent)
  if DATA_MODE == simulated:
      fetch sim /gtfs/static.zip → static_loader.load_gtfs
      if raw_pings is empty: simulate.backfill(days=SIM_BACKFILL_DAYS)   # in-process, fast
      source = HttpFeedSource(SIM_URL + "/api/realtime/VehiclePositions.pb?key=sim")
  else (live):
      require OTD_KEY; load OTD static GTFS once
      source = HttpFeedSource(OTD_BASE_URL + "/api/realtime/VehiclePositions.pb?key=" + OTD_KEY)
  processor.run_all(conn); backtest.run_backtest(conn)
loop forever:
  every POLL_INTERVAL_S [30]:    poller.ingest_fetch(conn, source, state)
  every PROCESS_INTERVAL_S [600]: processor.run_all(conn)
  every day at 03:00 IST:        backtest.run_backtest(conn)   (hold-out = yesterday)
  hourly:                         prune raw_pings older than RAW_RETENTION_DAYS
```

A failed fetch is still recorded in `feed_fetches` (`http_status`, `n_entities = 0`) and
never crashes the loop. Acceptance criterion 1: the poller runs unattended for 24 h.

## 3. Pipeline (inside `processor.run_all`)

```mermaid
flowchart TD
  RP[raw_pings] --> TP["snap to shape<br/>trip_pings"]
  RS[route_shapes / route_stops] --> TP
  TP --> SP["interpolate<br/>stop_passages + passage_gaps"]
  SP --> HW[headways]
  HW --> RM["route_metrics<br/>(EWT, ghost, gaps, index)"]
  GW["ghost_windows"] --> RM
  SH[sched_headways] --> RM
  RM --> SUM[route_summary]
  FF[feed_fetches] --> FH[feed_hourly]
  SP --> SO[segment_obs] --> ST["segment_times<br/>route_pace"]
```

Each stage `TRUNCATE`s and rebuilds its own tables in a transaction. They run in a fixed
order: `build_trip_pings → build_stop_passages → build_headways → build_ghost_windows →
build_route_metrics → build_route_summary → build_feed_hourly → build_segment_obs →
build_segment_times`.

## 4. Modules (single responsibility; signatures fixed in the stubs)

| Module | Owns | Key functions |
|---|---|---|
| `worker/config.py` | every constant + env var | `Settings` (frozen dataclass), `settings` |
| `worker/db.py` | connections, schema, COPY, meta | `connect()`, `init_schema(conn)`, `copy_rows(conn, table, cols, rows)`, `set_meta`, `get_meta`, `read_df(conn, sql, params)` |
| `worker/timeutil.py` | IST maths | `service_date(ts)`, `hour_of_day(ts)`, `day_type(d)`, `ist_iso(ts)`, `ts_at(d, secs)` |
| `worker/geo.py` | projection maths | `to_xy(lat, lon)`, `to_latlon(x, y)`, `shape_line(lats, lons)`, `project(line, xs, ys) -> (dist, off)` |
| `worker/feed_source.py` | where bytes come from | `FetchResult`, `FeedSource` protocol, `HttpFeedSource` |
| `worker/simulate.py` | synthetic network, live server, backfill | SIMULATOR.md §5–6 |
| `worker/static_loader.py` | GTFS → DB + derived static | `load_gtfs(conn, zip_path)`, `build_route_geometry(conn)`, `build_sched_headways(conn)` |
| `worker/poller.py` | parse, dedupe, clean, store | `parse_feed(b)`, `clean_entities(feed_ts, rows)`, `ingest_fetch(conn, source, state, at_ts=None)`, `PollerState`, `prune_raw_pings` |
| `worker/processor.py` | pings → passages → headways; calls metrics + eta builders | `run_all(conn)`, `build_trip_pings`, `build_stop_passages`, `build_headways`, `interpolate_passages(t, d, stop_d, max_gap)` |
| `worker/metrics.py` | METHODOLOGY §3–4 | `avg_wait`, `ewt`, `reliability_index`, `build_ghost_windows`, `build_route_metrics`, `build_route_summary`, `build_feed_hourly` |
| `worker/eta.py` | METHODOLOGY §5 | `build_segment_obs`, `build_segment_times`, `EtaModel.load(conn, exclude_date=None)`, `EtaModel.predict(...) -> EtaResult` |
| `worker/backtest.py` | METHODOLOGY §6 | `run_backtest(conn)` |
| `worker/run.py` | the service loop above | `main()`, `wait_for_db()` |
| `worker/tools/dump_pb.py` | debug: print a snapshot | `main()` |
| `api/main.py` | routes, caching, CORS | thin |
| `api/queries.py` | SQL per endpoint, health thresholds | one function per endpoint |
| `api/schemas.py` | Pydantic models | mirrors API.md |
| `api/deps.py` | DB pool, cached `EtaModel` | `get_conn()`, `get_eta_model()` |

**The ETA model is shared code.** The `api` image installs the `worker` package
(one `pyproject.toml` packages `worker` and `api`; both images `pip install -e .`), so `/api/stops/{id}/eta`
and `backtest.py` call the *same* `EtaModel.predict`. That's what keeps the back-test honest.

## 5. One live prediction

1. `now = time.time()` (sim and live both run on the wall clock).
2. For each route serving the stop, take the latest `trip_pings` row per vehicle with
   `now − 300 s ≤ ping_ts` and `dist_m < stop.dist_m`.
   Because `trip_pings` is rebuilt every 10 min, the API tops up with the newest `raw_pings`:
   it projects at most ~50 rows on the fly with `geo.project`.
3. `EtaModel.predict` → p10/p50/p90 → confidence → minutes; sort; return at most 8.

`EtaModel` loads once at API start-up and reloads when `meta.built_at` changes (checked at most every 60 s).

## 6. Non-functional targets

| Target | Value |
|---|---|
| Backfill (7 days) + first process | < 4 min |
| `process` re-run | < 2 min |
| `/api/routes`, `/api/feed/health` | < 200 ms warm (30 s in-memory cache) |
| `/api/stops/{id}/eta` | < 300 ms |
| Frontend | usable at 375 px |

## 7. Not built (designed for)

- **Multi-city:** every city-specific value is in `config.py`'s city block, so adding a
  `city` column is a contained change. Ship one city.
- **ML, payments, accounts, trip planning, rider check-ins, mobile app:** out of scope (PRD §4).
