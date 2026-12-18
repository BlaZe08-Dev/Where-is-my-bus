# Step 4: Processor: passages, metrics, segment times

## Built

- `worker/processor.py`: `interpolate_passages` (§2.4, pure), `make_trip_keys` (§2.3 fallback, vectorised),
  `build_trip_pings` (one shapely projection call per route, off-route drop, monotone `dist_m` via
  `np.maximum.accumulate`), `build_stop_passages` (one global `searchsorted` over every trip, with each trip
  offset by 1e7 m and brackets that cross a trip boundary masked out), `build_headways` (SQL `lag`), `run_all`
  (fixed ARCHITECTURE §3 order, timings, `meta.built_at`).
- `worker/metrics.py`: `build_ghost_windows` (SQL), `build_route_metrics` (EWT per stop via Σh²/2Σh, weighted
  by observed headways), `build_route_summary` (incl. bunching share and missing passage rate),
  `build_feed_hourly` (the 4 checks + stale/invalid share). Hours are IST clock hours.
- `worker/eta.py`: `build_segment_obs`, `build_segment_times` (+ `route_pace`, hour −1 = all day).
- `worker/run.py`: `run_process` at start-up and every `PROCESS_INTERVAL_S`. A failure is logged and the loop
  continues (this happened once during development and the poller kept going).
- Tests: `test_processor.py` (interpolation, trip-key fallback, passages vs truth, route scores),
  `test_metrics.py::test_ghost_windows`, and the `sim_day` session fixture in `conftest.py`.

## Deviations from docs (and why)

1. **Trip instance = (trip key, service_date).** GTFS trip_ids repeat every day, so a plain `trip_key = trip_id`
   would merge 7 days into one "trip" and break the §2.2 cumulative max. Every key is split on ping gaps
   > `RUN_SPLIT_GAP_S` (20 min, the same rule as §2.3), and the instance takes the IST date of its first ping,
   so a trip that crosses midnight stays whole. Documented in DATA_MODEL.md "Conventions".
2. **Schema: `passage_gaps` gets `service_date`, PK `(trip_id, service_date, stop_sequence)`.** Same reason:
   the old PK would keep one gap per stop per trip_id across all days. `schema.sql` and DATA_MODEL.md are
   updated. Existing volumes need `make reset` (`init_schema` is CREATE IF NOT EXISTS).
3. **Ghost windows only where the feed was watching.** A window counts only if it has a successful,
   non-duplicate fetch inside it and it ended before the last fetch. Otherwise a feed outage, or the
   future part of today, would show up as ghost buses. Windows are generated per scheduled trip and
   aggregated by `(route, window_start)`, so GTFS times past 24:00 don't double-create windows.
4. Ping gaps are attributed to the hour (and route) of the later ping. Route-hour `sched_headway_s` = the mean
   scheduled headway for that route, day type and hour across stops. The summary's `sched_headway_s` and
   `ewt_s` are `n_headways`-weighted means of the route-hour values.

## Known gaps

- **Ghost rates are near 0 even for poor routes** (11 ghost windows of 8,064). Sim outages cancel the trips that
  *start* in a 30–75 min stretch, but buses already on the road (trips are ~40–60 min) keep the route visible,
  and METHODOLOGY §3 says one visible bus clears the window. This works as specified ("deliberately
  conservative"). The poor/good gap therefore comes mostly from EWT. A per-direction or per-segment ghost
  rule would be a doc change. I haven't proposed one.
- `ping_gap_p90_s` is 40 s for every route (30 s polling + lag jitter). The sim's 2–6 min silences are
  under 10% of gaps, so P_gap is ~1.3 points everywhere.
- Good routes show 4–16% "bunching": the per-trip speed factor (lognormal σ 0.10) spreads headways along a
  long route even with 30 s dispatch jitter. This is real sim behaviour, not a bug.
- `route_summary` includes today's partial day (n_days = 8 for some routes).
- Process blocks the poll loop for ~31 s every 10 min, so about one poll is skipped each run.

## Gate output

```
== ruff
All checks passed!
== pytest
38 passed in 29.34s
== web
GATE: PASS
```

## Real numbers

`make process` on the 7-day backfill + live polls (1,396,179 raw_pings):

```
{'build_trip_pings': 15.15, 'build_stop_passages': 4.51, 'build_headways': 1.04, 'build_ghost_windows': 2.61,
 'build_route_metrics': 5.19, 'build_route_summary': 3.62, 'build_feed_hourly': 1.22, 'build_segment_obs': 0.78,
 'build_segment_times': 0.6, 'total': 34.72}          # < 2 min
```
Worker start-up run after the restart: `total: 30.94`.

`SELECT count(*) FROM route_summary WHERE reliability_index IS NOT NULL` → **12** (acceptance 3: ≥ 10).

| route | profile | n_headways | sched (s) | EWT (s) | ghost | gap p90 | bunching | missing | index |
|---|---|---|---|---|---|---|---|---|---|
| R01 | good | 23857 | 530 | 54.0 | 0.001 | 40 | 0.109 | 0.006 | 93.5 |
| R02 | fair | 22938 | 530 | 108.1 | 0.000 | 40 | 0.196 | 0.008 | 88.5 |
| R03 | poor | 11925 | 663 | 204.9 | 0.006 | 40 | 0.191 | 0.021 | 82.9 |
| R04 | good | 26071 | 398 | 51.2 | 0.000 | 40 | 0.156 | 0.006 | 92.2 |
| R05 | fair | 19567 | 399 | 82.7 | 0.000 | 40 | 0.191 | 0.013 | 88.3 |
| R06 | poor | 20286 | 531 | 204.1 | 0.000 | 40 | 0.243 | 0.014 | 79.4 |
| R07 | good | 10983 | 994 | 36.4 | 0.001 | 40 | 0.039 | 0.006 | 96.7 |
| R08 | fair | 26535 | 398 | 83.9 | 0.000 | 40 | 0.207 | 0.010 | 88.1 |
| R09 | poor | 9828 | 994 | 219.7 | 0.001 | 40 | 0.162 | 0.015 | 87.5 |
| R10 | good | 17616 | 398 | 34.1 | 0.000 | 40 | 0.097 | 0.006 | 94.4 |
| R11 | fair | 26354 | 398 | 92.7 | 0.000 | 40 | 0.215 | 0.011 | 87.0 |
| R12 | poor | 12956 | 664 | 205.2 | 0.006 | 40 | 0.215 | 0.019 | 82.8 |

Mean index: good **94.2**, fair 88.0, poor **83.2**: good > poor ✔ (and EWT ranks the profiles cleanly).

Row counts: trip_pings 1,396,136 · stop_passages 232,633 · passage_gaps 2,485 · headways 228,916 ·
ghost_windows 8,064 (11 ghosts) · route_metrics 2,016 (40 low-sample hours) · feed_hourly 169 ·
segment_obs 217,971 · segment_times 10,281 · route_pace 600 · fallback trip keys 512.

Passages vs simulator truth (main DB): 2026-12-13 median |err| 12.4 s (p90 26.4), 2026-12-16 12.4 s (p90 26.2),
~95% of passages matched by trip_id (the rest use fallback keys). Feed Health: the injected 40-min lag stretch
shows as hourly freshness medians of 124–171 s.
