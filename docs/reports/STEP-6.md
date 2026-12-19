# Step 6: FastAPI endpoints

## Built

- `api/queries.py`: one function per endpoint. `routes` (route_summary ⟕ gtfs_routes, sorted in Python, nulls last,
  `label` via `worker.metrics.label`, `low_sample` = `n_headways < MIN_SCORE_HEADWAYS`), `route_detail` (score,
  FRONTEND §Copy `summary_text`, `ST_AsGeoJSON` shape, stops, live vehicles, 120 s histogram capped at 3× scheduled
  headway with an open last bin and zero-filled gaps), `route_hourly`, `search_stops` (ILIKE with escaped wildcards,
  or exact id, max 20), `nearby_stops` (PostGIS `ST_DWithin`/`ST_Distance` on geography, `CITY_BBOX` guard, max 15,
  `next` = first 2 of `stop_eta`), `stop_eta`, `feed_health`, `backtest` (+ verdict text; adds METHODOLOGY §6's
  "too narrow" sentence when pooled coverage < 70%). `_now()` is the one wall-clock hook (tests pin it).
- `api/deps.py`: `get_eta_model` loads `EtaModel` lazily and reloads when `meta.built_at` changes, checked ≤ every 60 s.
- `api/main.py`: the 8 new routes, each with `response_model`; 30 s TTL cache on `/api/routes*`, `/api/feed/health`,
  `/api/backtest` (not-found results are not cached); 404 `route not found` / `stop not found` / `backtest not run`.
- `api/schemas.py` + `web/src/types.ts`: `Meta.map_center`, `NearbyStops` / `NearbyStop` / `NearbyArrival`.
- `tests/api/test_api.py` (6 tests, slow): every endpoint 200 + schema-valid, routes sort and `min_samples`, 404s
  (incl. backtest not run), ETA invariant over 30 stops, health statuses vs thresholds, nearby sorted / ≤ 2 `next` /
  far-away → `[]` / radius 5000 → 422.

## Deviations from docs (and why)

- **API tests use `two_days`, not a 1-day fixture.** tests/api runs before tests/worker; building `sim_day` there would
  let later `clean_db` tests wipe it before `test_processor` uses the cached fixture. `two_days` is used by
  `test_backtest.py` straight after, and it lets the `/api/backtest` test run a real back-test.
- **Live vehicle state comes from `raw_pings` only** (latest ping per vehicle in the last 300 s, snapped with
  `geo.project`, off-route > `OFFROUTE_M` dropped), not "`trip_pings` topped up with raw_pings" (ARCHITECTURE §5). The
  newest raw ping is always at least as fresh as `trip_pings`, so the top-up would always win. The cost: no monotone
  clamp on `dist_m`, so GPS noise right at a stop can flip one prediction. The same helper feeds `vehicles` in route
  detail. For a ping with no trip_id, `trip_key` is `route:vehicle`.
- `_live_pings` filters on `raw_pings.route_id` (indexed). Pings carrying only a trip_id are skipped. The sim always
  sends route_id (0 NULL rows); marked `shortcut:` for live OTD.
- Hourly `n_headways` is the **sum** over service days (the sample size behind the cell); the metrics are means.
- `order` defaults to `asc` for every sort key (API.md only names the reliability_index default).
- Arrivals can read "about 0 min (0-0)" when the last ping is just before the stop: §5 clips `eta_s` at 0.

## Known gaps

- Feed Health `series` had 15 hourly points, not 24, at check time: the backfill ends at 2026-12-18 24:00 and the
  live poller had only just started on 2026-12-19. The data really has that gap.
- `/api/stops/nearby` runs `stop_eta` once per stop (≤ 15 queries). Measured fast enough; not batched.
- Today (Saturday) every live ETA showed fallback level 1 / medium: there are only 2 weekend days of segment samples, so
  most weekend segment-hours have < 20 trips. Works as specified.
- The `EtaModel` loads on the first ETA request (no start-up preload, which would hit the main DB under tests).

## Gate output

```
65 passed, 1 warning in 83.78s (0:01:23)
== web
> tsc --noEmit
> vite build
✓ built in 167ms
GATE: PASS
```
(Warning: Starlette's httpx TestClient deprecation, harmless.)

## Real numbers

`make up`, then curl against the main DB (2026-12-19 11:25 IST):

- `/openapi.json`: 10 paths = the 9 in API.md + `/api/health`. `/docs` 200, web 200, web proxy `/api/meta` 200.
- `/api/meta`: `data_mode simulated`, `holdout_date 2026-12-18`, `n_routes 12`, `map_center [28.6139, 77.209]`.
- `/api/routes`: 12 routes, worst R06 62.1 Fair (n_headways 18,065). `?sort=ewt_s&order=desc` → EWT
  [420, 347, 336, 307, 130, 101, 98, 97, 56, 53, 35, 32] s.
- `/api/routes/R06`: 3 summary sentences (27% bunching, ~5 min extra wait, 13% ghost windows), 47 shape points,
  24 stops, 9 live vehicles, 14 histogram bins. `/hourly`: 16 weekday + 16 weekend hours. `/api/routes/NOPE` → 404.
- `/api/stops?q=vihar` → 20 hits; `?q=S0612` → exactly that stop.
- `/api/stops/S0612/eta`: 5 arrivals, e.g. "about 5 min (3-6)", "about 10 min (8-13)". **Warm latency 7–8 ms**
  (5 calls; target < 300 ms).
- `/api/stops/nearby` at S0612: 3 stops at 0 / 469 / 530 m, 2 `next` each. `lat=0&lon=0` → `{"stops": []}` 200.
  `radius_m=5000` → 422.
- `/api/feed/health` (24 h): freshness 17 s ok, duplicates 4.4% warn, ping gap p90 40 s ok, missing trip 4.6% warn,
  stale 0.9% ok, invalid 0.3% ok; 1,575 fetches. Cached: 1–2 ms. `/api/routes` cached: ~2 ms.
- `/api/backtest`: hold-out 2026-12-18, pooled n 9,651, coverage 0.739, MAE 55.3 s vs baseline 113.7 s. Verdict:
  "…contained the real arrival 74% of the time (target 80%). Our central estimate was 51% closer than a simple
  distance-over-speed guess."

## Step 6b: arriving-now and route fallback

- `EtaResult`: when `ceil(p90/60) ≤ 1` it reports `eta_min 0, p10_min 0, p90_min 1`, text "arriving now".
  `EtaModel.predict` treats a bus as past the stop once `dist_m ≥ stop.dist_m − PASSED_STOP_M` (new config, 30 m).
  The API pre-filter uses the same margin. Both live in the shared ETA code, so the back-test uses them too.
- Docs: API.md (stop ETA + nearby sections), **METHODOLOGY §5 steps 1 and 7** (also edited, because that is the
  ETA spec and would otherwise contradict the code), and BUILD_PLAN step 8 (route_id lookup from gtfs_trips for
  pings with only a trip_id; count pings with neither in `n_missing_trip`; fixture test).
- Tests: `test_arriving_now` and two boundary cases in `test_passed_stop_is_none` (1471 m → passed, 1469 m → not, stop
  at 1500 m). The random-state property test now keeps buses ≥ 31 m before the stop. The API test accepts the
  arriving-now form.
- Gate: `66 passed`, `GATE: PASS`. Back-test re-run: n 9,651, coverage 0.739, MAE 55.3 s / baseline 113.7 s (unchanged).
  Live scan of every stop: 637 arrivals, 34 "arriving now", no "about 0 min (0-0)" left, invariant holds for all.
