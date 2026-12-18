# Testing

## 1. Acceptance criteria (from the brief §10) → how each is proven

| # | Criterion | Proof | Step |
|---|---|---|---|
| 1 | Poller runs unattended 24 h without crashing and logs every fetch in `feed_fetches` | `run.py` loop catches all fetch errors; `test_run.py::test_loop_survives_errors` (stub source raising, timing out, returning garbage); a 24 h soak while the team sleeps; the report shows `count(*)` ≈ 2,880 per day | 3, 8 |
| 2 | Duplicate fetches are detected and not double-counted | `test_poller.py::test_replayed_duplicate` | 3 |
| 3 | ≥ 10 routes have a reliability_index with a visible sample size | SQL check in the step 4 report + a scorecards screenshot | 4, 7 |
| 4 | EWT matches a hand calculation (unit test) | `test_metrics.py::test_avg_wait_and_ewt_hand_calc` | 4 |
| 5 | Ghost logic: 0 for continuous service, high for an injected outage | `test_metrics.py::test_ghost_windows` | 4 |
| 6 | ETA returns p10, central, p90 with p10 ≤ p90 | `test_eta.py::test_quantile_order_property`, `tests/api/test_eta_endpoint.py` | 5, 6 |
| 7 | Back-test reports coverage and MAE, shown on Methodology | `test_backtest.py` + Methodology screenshot | 5, 7 |
| 8 | Feed Health shows ≥ 4 checks with 24 h charts | `tests/api/test_health.py` (≥ 4 checks, ≥ 1 series point) + screenshot | 6, 7 |
| 9 | Works on a phone-sized screen and shows last-updated times | manual check at 375 px, recorded in the step 7 report | 7 |
| 10 | README: start everything with one `docker compose up` | a fresh clone → `cp .env.example .env && docker compose up --build` works | 8 |

## 2. Layout

```
tests/
  conftest.py            # DB fixtures (below)
  fixtures/              # small hand-built FeedMessage .pb files, tiny GTFS
  worker/test_db.py  test_timeutil.py  test_geo.py  test_simulate.py  test_static_loader.py
         test_poller.py  test_processor.py  test_metrics.py  test_eta.py  test_backtest.py  test_run.py
  api/   test_routes.py  test_stops.py  test_eta_endpoint.py  test_health.py  test_backtest_api.py
```

## 3. Database fixtures

- Tests use `TEST_DATABASE_URL` (database `bustruth_test`, created by `db/002_test_db.sh`).
  **Never** point tests at the main database.
- `db` fixture (session): `init_schema`, then `TRUNCATE` every table before each test that asks
  for `clean_db`.
- `sim_day` fixture (session, slow): build the network, backfill **one** weekday and run
  `processor.run_all`. Reused by the processor, metrics, eta and api tests. Mark tests that use
  it `@pytest.mark.slow`; `make test` runs everything, `make test-fast` skips slow tests.
- `two_days` fixture: two weekdays for back-test tests.
- Pure-function tests (avg_wait, interpolation, reliability formula, quantile order) need no DB.

## 4. Rules

- Unit-test every formula in METHODOLOGY.md with numbers you can check by hand. Write the
  hand calculation in a comment.
- No test may depend on wall-clock time. Pass `at_ts` / `now` explicitly.
- Seeds are fixed. A flaky test is a bug.
- Never claim a pass without pasting the pytest summary line.
