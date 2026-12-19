# Build plan: 8 steps

Work through the steps in order. Each one ends with `make gate` passing, `make up` running,
a report in `docs/reports/STEP-<n>.md`, ticks in `PROGRESS.md`, and a commit. The app
stays runnable after every step.

To start a step in Claude Code: `/step <n>` (see `.claude/commands/step.md`), or say
"Do step <n> from docs/BUILD_PLAN.md".

---

## Step 0: Initialise (5 min, the user or Claude)

```bash
cd ~/Projects/bustruth && bash setup/install.sh && git init -b main && git add -A && git commit -m "step 0: docs and scaffold"
```
Done when: `.claude/` and `Makefile` exist and `git log` shows the commit.

---

## Step 1: Repo layout, compose, env, schema (≈45 min)

**Goal:** `make up` starts db, sim, worker, api and web, all healthy, with an empty-but-valid app.

Already in the scaffold (verify; fix only if broken): `docker-compose.yml`, `.env.example`, `Makefile`,
`pyproject.toml`, the three Dockerfiles, `db/schema.sql`, `db/002_test_db.sh`, `worker/config.py`, `db.py`,
`timeutil.py`, `geo.py`, `feed_source.py`, `run.py` (step-1 behaviour), `api/main.py` (`/api/health`,
`/api/meta`), `api/schemas.py`, `web/src/types.ts`, `tests/conftest.py`, and the pure-formula tests.

To build in this step:
- **Web scaffold:** Vite React-TS in `web/` (keep the existing `src/types.ts`), `package.json` scripts
  `dev`, `build`, `typecheck` (`tsc --noEmit`), `vite.config.ts` proxying `/api` → `process.env.VITE_API_TARGET ?? "http://localhost:8000"`;
  install react-router-dom, recharts, maplibre-gl. `src/api.ts` with a `getMeta()`; `Layout`, `SimBanner`
  (from `/api/meta`), and five placeholder pages ("Coming in step 7").
- **sim placeholder:** `simulate.serve()` answers `GET /health` with `{"ok": true}` so the `sim` service stays up
  (the feed endpoint arrives in step 2).
- `tests/worker/test_db.py` (below).

Details:
- `db` runs `schema.sql` and `002_test_db.sh` only on a fresh volume; `worker` also runs `init_schema` on start.
- `api` and `worker` mount the source for dev, so code changes apply without rebuilding (`--reload` for the api; restart the worker).

Tests: `tests/worker/test_db.py`: `init_schema` is idempotent (run twice) and every
table in DATA_MODEL.md exists; `tests/worker/test_timeutil.py`: IST date/hour edge cases around midnight.

Done when: `make up` → all 5 services up; http://localhost:5173 shows the layout with 5 nav
links; http://localhost:8000/docs loads; `make gate` passes.
Commit: `step 1: compose, schema, scaffold`

---

## Step 2: Simulator (≈1.5 h)

**Goal:** `sim` serves a realistic, faulty `VehiclePositions.pb` for 12 routes, plus a static GTFS zip.

Files: `worker/simulate.py` (uses the existing `geo.py`, `feed_source.py`). Spec: **SIMULATOR.md** (all of it).
You may refine the `DayPlan` fields in the stub; keep the public functions' signatures.

Details: implement `build_network`, `write_gtfs`, `build_day_plan`, `snapshot`, `SimFeedSource`,
and the `gtfs` and `serve` subcommands (the stdlib `http.server` or a tiny FastAPI app is fine).
`backfill` comes in step 3 (it needs the poller). Write the truth CSVs.

Tests (`tests/worker/test_simulate.py`):
- same seed → identical `.pb` bytes for the same `at_ts`; different date → different plan
- 12 routes, each 14–24 stops, every shape point inside `CITY_BBOX`
- over one simulated day: duplicate snapshots are 3–8% of polls; ~4% of trips have empty trip_id;
  poor-profile routes have ≥ 1 outage; some entities have lat = lon = 0
- the static zip parses with pandas and stop_times are monotone per trip

Done when: `curl -s localhost:8090/api/realtime/VehiclePositions.pb?key=x | python -m worker.tools.dump_pb`
(already in the scaffold; also `make dump`) shows ~40–60 vehicles during service hours.
Commit: `step 2: synthetic Delhi-style GTFS + GTFS-RT simulator`

---

## Step 3: Static loader + poller + backfill (≈1 h)

**Goal:** the worker loads static GTFS, backfills 7 days, then polls the sim every 30 s
and records every drop.

Files: `worker/static_loader.py`, `worker/poller.py`, `worker/run.py` (the loop from ARCHITECTURE §2,
minus processing), the `backfill` subcommand in `simulate.py`.

Details: METHODOLOGY §1 exactly. `PollerState` remembers the previous `feed_ts`. Use
`INSERT … ON CONFLICT (vehicle_id, ping_ts) DO NOTHING` through a temp table + COPY, so
`n_dup_ping` = staged − inserted. `geom` is filled in SQL. `static_loader` also builds
`route_shapes`, `route_stops` (shapely project of each stop) and `sched_headways`.

Tests: `test_poller.py`: a replayed duplicate snapshot → `is_duplicate=true`, 0 pings stored
(acceptance 2); stale/invalid/dup-ping/missing-trip counts on a hand-built FeedMessage;
`test_static_loader.py`: `route_stops.dist_m` strictly increasing; sched_headways equal the
route's configured headway.

Done when: after `make up`, the `feed_fetches` row count grows by 2 per minute; `raw_pings` has
~800k backfilled rows; `SELECT sum(n_stale), sum(n_invalid), sum(n_dup_ping), sum(n_missing_trip), count(*) FILTER (WHERE is_duplicate) FROM feed_fetches` are all > 0.
Commit: `step 3: static loader, poller with dedupe and drop logging, 7-day backfill`

---

## Step 4: Processor: passages, metrics, segment times (≈2 h)

**Goal:** route_metrics and segment_times are filled; ≥ 10 routes have a reliability index.

Files: `worker/processor.py`, `worker/metrics.py`, `worker/eta.py` (only `build_segment_obs`,
`build_segment_times`), and `run.py` calls `processor.run_all` at start-up and every 10 min.

Details: METHODOLOGY §2, §3, §4 exactly, including the trip-key fallback, `passage_gaps`,
`feed_hourly`, `route_summary` and `route_pace`.

Tests:
- `test_metrics.py::test_avg_wait_and_ewt_hand_calc`: headways [300,300,300,300] → avg wait 150;
  observed [60,540,60,540] vs scheduled [300]*4 → EWT = 246 − 150 = 96 s (acceptance 4)
- `test_metrics.py::test_ghost_windows`: continuous service → 0; a sim route with an injected
  60-min outage → ≥ 4 ghost windows (acceptance 5)
- `test_metrics.py::test_reliability_index_formula`: three hand cases incl. clipping
- `test_processor.py::test_interpolation`: synthetic t/d arrays → exact passage times; gap > 120 s → skipped
- `test_processor.py::test_passages_match_truth`: one simulated day, median |interpolated − truth| < 15 s
- `test_processor.py::test_trip_key_fallback`: missing trip_id pings are split into runs correctly

Done when: `SELECT count(*) FROM route_summary WHERE reliability_index IS NOT NULL` ≥ 10 (acceptance 3);
good-profile routes score higher than poor-profile ones on average; `process` takes < 2 min.
Commit: `step 4: stop passages, EWT, ghost rate, ping gaps, reliability index, segment times`

---

## Step 5: ETA ranges + back-test (≈1.5 h)

**Goal:** `EtaModel.predict` works (METHODOLOGY §5); the back-test fills `backtest_summary` (§6).

Files: `worker/eta.py` (`EtaModel`, `EtaResult`), `worker/backtest.py`; `run.py` runs the
back-test after start-up processing and daily at 03:00 IST; `make backtest`.

Tests:
- `test_eta.py`: p10 ≤ p50 ≤ p90 always (acceptance 6, property test over 200 random states);
  fallback levels trigger with < 20 samples; confidence rules; a bus past the stop → None
- `test_backtest.py`: on a 2-day fixture, it writes summary rows for horizons 0/5/10/15 and coverage ∈ [0, 1];
  the baseline is computed from training days only (no hold-out leakage)

Done when: `SELECT * FROM backtest_summary` shows n > 1000 pooled and coverage between 0.5 and 0.95;
the step report records the real numbers (acceptance 7: the UI part is in step 7).
Commit: `step 5: ETA ranges by resampling, hold-out back-test with MAE, coverage, baseline`

---

## Step 6: FastAPI endpoints (≈1 h)

**Goal:** every endpoint in API.md returns the documented shape from real tables.

Files: `api/main.py`, `api/queries.py`, `api/schemas.py`, `api/deps.py`.

Tests (`tests/api/`): every endpoint returns 200 and validates against its schema on the test DB
(seeded by a 1-day mini backfill fixture); `/api/routes?sort=ewt_s&order=desc` is sorted;
`min_samples` filters; unknown route → 404; ETA invariant `p10_min ≤ eta_min ≤ p90_min`;
health check statuses follow the thresholds; `/api/stops/nearby` returns stops sorted by
`distance_m`, each with at most 2 `next`, and far-away coordinates return `"stops": []` with 200.
`/api/meta` carries `map_center` (add it to `schemas.py` and `web/src/types.ts`).

Done when: http://localhost:8000/docs lists all 9 endpoints; `curl` on each returns real data;
`/api/stops/{id}/eta` answers in < 300 ms.
Commit: `step 6: API endpoints per contract`

---

## Step 7: Frontend (≈3 h; may start in parallel after step 1 using mocks)

**Goal:** the five Must screens from FRONTEND.md, mobile-friendly, on the real API.

Files: `web/src/**`. Spec: FRONTEND.md + web/CLAUDE.md.

Tests: `npm run typecheck` and `npm run build` pass. Manual checklist (put it in the report):
each page at 375 px and 1280 px; loading/error/empty states; sample sizes visible; "Updated"
time and ping age on live views; Methodology shows the back-test numbers and the formula (acceptance 7, 8, 9);
Stop ETA "Near me" / "Use demo location", map tap re-search, and the no-stops message (FRONTEND.md).

Done when: the demo script (PRD §7) can be clicked through.
Commit: `step 7: scorecards, route detail, stop ETA, feed health, methodology`

---

## Step 8: Real OTD feed + data labelling (≈45 min)

**Goal:** with `OTD_KEY` set and `DATA_MODE=live`, the worker polls OTD instead of the sim. The UI
says clearly which data is simulated or live.

Files: `worker/run.py` (live branch: SIMULATOR §8), `worker/static_loader.py` (download the OTD
static zip if a URL is given), `Makefile` (`make reset-live`), the web `SimBanner` → `DataModeBanner`
(yellow "Simulated data…" / green "Live data from Delhi OTD"), a footer line, and route detail
"Source: …". README section "Switching to live OTD data".

Details: refuse to start live mode without `OTD_KEY`; never mix modes in one DB; record
`feed_fetches.source`. When `route_id` is missing but `trip_id` is present, look up `route_id` from
`gtfs_trips`; count pings with neither in `n_missing_trip`. Test with a fixture entity that has only
`trip_id`. If no key is available tonight, implement and unit-test the branch with a
recorded `.pb` fixture served by a stub HTTP server, and say so in the report.

Tests: `test_run_live.py`: live mode without a key raises a clear error; with a stub server URL,
one `ingest_fetch` stores pings with `source='otd'`.

Done when: acceptance criteria 1–10 (TESTING.md §1) are each checked and noted in `docs/reports/STEP-8.md`;
README lets a new developer start everything with one `docker compose up` (acceptance 10).
Commit: `step 8: live OTD switch and data-mode labelling`

## Step 9: My commute with Geniffy (≈1 h; required by Studio1)

**Goal:** a rider saves their commute in words; the Stop ETA page shows that route's score and the next arrivals as
ranges, with a "Remembered by Geniffy" source line. Spec: API.md `/api/me/*`, FRONTEND.md "My commute card", D14.

Files: `api/geniffy_client.py`, `api/me.py`, schemas, `worker/config.py` (`GENIFFY_API_KEY`), `pyproject.toml`,
`.env.example`, `web/src/components/MyCommute.tsx`, `api.ts`/`types.ts`, StopEta + RouteDetail, README section.

Tests: `tests/api/test_me.py` with Geniffy mocked: add/search/ask/forget, matching, hint, no key → 503,
RateLimitError → 503, bad rider_id → 422.

Done when: gate passes; with a key, save → score + range + source line; without, a grey note and nothing else changes.
Commit: `step 9: My commute with Geniffy`
