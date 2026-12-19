# Step 5: ETA ranges + back-test

## Built

- `worker/eta.py`: `EtaModel.__init__(stops, seg_pools, pace_pools, seed)` (new, so tests can build a model
  without the DB), `EtaModel.load(conn, exclude_date, seed)` (segment pools and hour/all-day pace pools are built
  from `segment_obs`, minus the excluded date) and `EtaModel.predict` (METHODOLOGY §5 steps 1–7: 500 seeded
  resamples, fallback levels 0/1/2 at `MIN_SEGMENT_N`, confidence rules, 25% widening when confidence is low).
- `worker/backtest.py`: `run_backtest(conn)` (§6). It samples up to 4,000 hold-out arrivals with a seeded RNG
  (`[SIM_SEED, yyyymmdd]`). For each horizon it takes the vehicle state with `pd.merge_asof` (latest trip ping
  ≤ t, at most `STALE_S` old). The baseline speed comes from training-day `segment_obs` only. Results are written
  with COPY. One `GROUPING SETS` query writes the summary per horizon plus the pooled row (horizon 0).
- `worker/run.py`: at start-up it runs process, then the back-test, then the daily back-test at 03:00 IST
  (`next_backtest_ts`). `run_process` is now `run_stage(conn, name, fn)` for both. Errors are logged and the loop
  carries on.
- Tests: `tests/worker/test_eta.py` (17 tests: a hand calculation, the 200-state p10≤p50≤p90 property, fallback
  levels, confidence rules, widening, passed stop → None). `tests/worker/test_backtest.py` (2 tests, slow): summary
  rows 0/5/10/15 with coverage in [0,1], and no hold-out leakage (×10 on the hold-out day's `segment_obs` leaves
  baseline and p50 unchanged). `two_days` fixture added to `tests/conftest.py`.

## Deviations from docs (and why)

- `predict` also returns None for an unknown route/stop, or when the route has no samples at all for that day type
  (level 2 has nothing to draw from). §5 only lists "bus has passed".
- After widening, p10 is clipped at 0. §5 already clips `eta_s` at 0, so a negative p10 would make no sense.
- If the bus is before the first stop, f is capped at 1 (whole first segment). §5 doesn't cover this case.
- `route_index` for confidence comes from `route_summary`, which includes the hold-out day. It only affects
  confidence and widening, never the draws.
- Daily 03:00 run in sim mode: the hold-out stays `meta.holdout_date` (stub docstring). ARCHITECTURE §2 says
  "yesterday", which is the live-mode branch.
- Confidence thresholds (180/60 s, index 50/75, 0.25) stay inline as METHODOLOGY literals, not in `config.py`.

## Known gaps

- Pooled coverage is 0.68, below the 0.70 line. Ranges are too narrow, as §5 predicts: independent segment draws
  ignore the trip-level factor. The Methodology page must say so (step 7). The stretch fix (one shared quantile per
  resample) is not done.
- No level-2 predictions occurred on the real data (7 days give enough pace samples), so the level-2 path is only
  covered by unit tests.

## Gate output

```
== ruff
All checks passed!
== pytest
.........................................................                [100%]
57 passed in 60.84s (0:01:00)
== web
✓ built in 113ms
GATE: PASS
```
New tests: `19 passed in 33.81s` (test_eta.py 17, test_backtest.py 2).

## Real numbers

`make backtest` on the 7-day sim DB (hold-out 2026-12-18), 3.4 s wall time:

| horizon_min | n | MAE p50 (s) | baseline MAE (s) | coverage | median width (s) |
|---|---|---|---|---|---|
| 0 (pooled) | 9651 | 55.4 | 113.7 | 0.682 | 132.1 |
| 5 | 3632 | 34.5 | 64.1 | 0.737 | 95.5 |
| 10 | 3211 | 56.8 | 117.8 | 0.678 | 136.9 |
| 15 | 2808 | 80.9 | 173.2 | 0.614 | 169.9 |

Fallback levels: 0 → 7,045, 1 → 2,606, 2 → 0. The worker's start-up run logged `backtest done` at coverage 0.683
(segment_obs had picked up a few more live pings). Done when: pooled n > 1000 ✓, coverage in 0.5–0.95 ✓.
