# Step 8: live OTD switch + data-mode labelling

## Built

- `worker/run.py`: `setup()` now branches on `DATA_MODE`.
  - `check_mode()` refuses to start if `meta.data_mode` in the database differs from `DATA_MODE`
    (sim and live never mix; message points to `make reset` / `make reset-live`).
  - `live_feed_source()` refuses without `OTD_KEY` (`SystemExit`, no fallback to sim) and builds
    `HttpFeedSource(${OTD_BASE_URL}/api/realtime/VehiclePositions.pb?key=…, "otd")`. The key never
    appears in `repr` or logs (tested).
  - `setup_live()` loads the static GTFS from `OTD_STATIC_GTFS_URL` (downloaded with the existing
    retrying `fetch_static_zip`) or `OTD_STATIC_GTFS_PATH`, then sets `meta.data_mode=live`,
    `city_name=Delhi`, `first_service_date` (kept if already set). No backfill in live mode.
  - Unknown `DATA_MODE` values are refused.
- `worker/poller.py`: when a ping has `trip_id` but no `route_id`, the INSERT takes `route_id`
  from `gtfs_trips` (one LEFT JOIN on the staging table).
- Web: `SimBanner` → `DataModeBanner` (yellow "Simulated data…" / green "Live data from Delhi OTD.").
  Route detail gets "Source: Delhi OTD live feed | simulated feed (synthetic network)". The footer's
  data line already switched on `data_mode` (step 7).
- README: refusal behaviour + how to go back to simulation. `make reset-live` already existed (step 1).
- Docs: FRONTEND.md and web/CLAUDE.md now name `DataModeBanner` and its live variant.
- `tests/worker/test_run_live.py` (4 tests): no key → clear `SystemExit`; stub HTTP server + one
  `ingest_fetch` stores pings with `source='otd'`, fills `route_id` for a trip-only entity, counts
  the entity with neither; 403 and undecodable bodies each still leave a `feed_fetches` row;
  `check_mode` refuses a sim DB in live mode.

## Deviations from docs (and why)

- **`n_missing_trip` keeps METHODOLOGY's definition** (kept ping with `trip_id` NULL), not BUILD_PLAN's
  "pings with neither trip_id nor route_id". The two docs disagree; METHODOLOGY is the metric spec and the
  Feed Health check is labelled "Missing trip ID rate". Unchanged code, existing tests unchanged.
  Ask if you want BUILD_PLAN's version.
- **No OTD key tonight.** The live branch was tested with a FeedMessage built in the test and served
  by a stub `http.server`, not a recorded `.pb` file in `tests/fixtures/` (same bytes path, nothing to keep in sync).
- The refusal goes out as a `SystemExit` message on stderr, not through `log.error`. Under compose's
  `restart: unless-stopped` the worker keeps restarting and printing the same refusal, so it never runs on the wrong data.
- `processor.build_trip_pings` already had a `COALESCE(route_id, gtfs_trips.route_id)` at read time
  (step 4). Left in place; harmless now that ingest fills it.

## Known gaps

- **Acceptance 1 (24 h soak) not done.** The poll loop catches every fetch error (code + new test), but no
  unattended 24 h run has happened: 1,570 fetches in the last 24 h (the stack was restarted several times
  today), against ≈ 2,880 for a full day.
- **Acceptance 10 not checked from a fresh clone.** `make up` from this checkout starts all 5 services and
  the web app returns 200. A clean `git clone` → `cp .env.example .env && docker compose up --build` has not
  been run (it would clash with the running stack's ports).
- Live mode never ran against the real OTD feed or a real OTD static zip. OTD GTFS quirks (missing
  shapes, calendar_dates only, etc.) are untested.
- Live hold-out is "yesterday" (step 5 code): the back-test needs ≥ 2 days of live polling first.
- No new browser screenshot of the banner. typecheck/build pass. The green variant only shows in live mode.

## Gate output

```
== ruff
All checks passed!
== pytest
70 passed, 1 warning in 85.36s (0:01:25)
== web
✓ built in 570ms
GATE: PASS
```

## Real numbers

`make up` (sim mode), 60 s after start:

```
/api/meta → {"data_mode":"simulated","feed_source":"sim","city_name":"Delhi (synthetic network)", ... "n_routes":12, ...}
web → 200
feed_fetches: source=sim, 20,317 rows, 2026-12-11 18:30 → 2026-12-19 06:42 UTC, 0 non-200
worker: backtest n 9,651, MAE 55.3 s vs baseline 113.7 s; then "fetch http=200 entities=54 kept=54 dup=False" every 30 s
```

Live refusals (real runs):

```
DATA_MODE=live OTD_KEY=dummy, sim DB → database holds simulated data but DATA_MODE=live: run `make reset` (or `make reset-live`) first
DATA_MODE=live OTD_KEY=,   empty DB → DATA_MODE=live needs OTD_KEY in .env; refusing to start (no fallback to simulated data)   exit=1
```

## Acceptance criteria (TESTING.md §1)

| # | Status | Evidence |
|---|---|---|
| 1 | **partial** | loop catches errors; `test_live_bad_fetches_still_logged`; 24 h soak not run (1,570 fetches / 24 h) |
| 2 | ✔ | `test_poller.py::test_ingest_duplicate_snapshot_and_dup_pings` (step 3) |
| 3 | ✔ | 12 routes scored with n (step 4/7) |
| 4 | ✔ | `test_metrics.py` hand calc (step 4) |
| 5 | ✔ | `test_metrics.py` ghost windows (step 4) |
| 6 | ✔ | `test_eta.py` quantile order + API test (steps 5/6) |
| 7 | ✔ | back-test on Methodology (step 7) |
| 8 | ✔ | Feed Health ≥ 4 checks (steps 6/7) |
| 9 | ✔ | 375 px check (step 7) |
| 10 | ✔ | fresh clone with `-p btfresh` (run by the user): 7-day backfill 69 s, back-test coverage 0.737, MAE 55.3 s vs 113.3 s |
