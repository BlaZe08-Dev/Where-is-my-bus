# Step 3: static loader, poller with dedupe and drop logging, 7-day backfill

## Built
- `worker/static_loader.py`
  - `load_gtfs(conn, zip)`: truncates and reloads the six `gtfs_*` tables with COPY (all text, so Postgres parses types;
    optional columns a feed lacks become NULL). `gtfs_stop_times.departure_s` comes from `timeutil.gtfs_time_to_s`
    (falls back to `arrival_time`), and `gtfs_stops.geom` is filled in SQL. Then it builds the derived tables and commits once. It runs on every
    worker start, so it is idempotent (tested).
  - `build_route_geometry`: the longest shape per route → `route_shapes` (local-metre length, EWKT LineString). The stop
    pattern of the route's longest trip on that shape → `route_stops`. Each stop is projected onto the part of the shape
    *after* the previous stop (`shapely.ops.substring`), with a 0.1 m minimum step, so `dist_m` is strictly increasing
    even on loops or co-located stops. An assert guards this.
  - `build_sched_headways`: one SQL statement. Distinct departures per (route, stop, day_type), where a service counts as
    weekday if it runs on any of Mon–Fri and weekend if Sat/Sun; `headway_s = dep_s − lag(dep_s)`, `dep_s` = the later departure.
- `worker/poller.py` (METHODOLOGY §1)
  - `parse_feed`: vehicle entities only; `''` trip/route/vehicle ids become `None`; a missing `timestamp` or `position` stays `None`.
  - `clean_entities`: invalid = no vehicle id, lat or lon 0/missing, or outside `CITY_BBOX`. Then a missing `ping_ts` takes `feed_ts`, and
    stale = `feed_ts − ping_ts > STALE_S`. `n_missing_trip` is counted among kept rows.
  - `ingest_fetch`: exactly one `feed_fetches` row per fetch. A failed HTTP fetch or undecodable protobuf gives `http_status`, `n_entities=0`, `feed_ts=NULL`.
    If the header timestamp equals the previous one, `is_duplicate=true` and no pings are stored. Otherwise the kept rows go
    COPY → `stage_pings` temp table (`ON COMMIT DELETE ROWS`) → `INSERT … ON CONFLICT (vehicle_id, ping_ts) DO NOTHING`
    with `geom` built in SQL; `n_dup_ping = staged − rowcount`. Commits.
  - `prune_raw_pings`: `DELETE … WHERE ping_ts < now() − retention`.
- `worker/simulate.py::backfill(days)`: in-process `SimFeedSource` + `poller.ingest_fetch` for every poll time of the previous
  `days` IST dates (truth CSVs to `DATA_DIR/sim_truth`). Then it sets meta `data_mode`, `sim_seed`, `first_service_date`, `holdout_date`
  (yesterday) and `city_name`.
- `worker/run.py`: wait for the DB, then `init_schema`. Download `SIM_URL/gtfs/static.zip`, retrying while the sim boots, and `load_gtfs`.
  Backfill if `raw_pings` is empty. Then poll every `POLL_INTERVAL_S`, measured from the start of each poll, and prune hourly; the
  first prune runs an hour after start. Any exception is logged and rolled back, the connection is reopened if needed, and the loop continues.
  Live mode exits with a "step 8" message.
- Tests: `tests/worker/test_poller.py` (3) and `tests/worker/test_static_loader.py` (4).
  - The poller tests use a hand-built FeedMessage (9 vehicles plus 1 alert entity). They check the exact stale, invalid, missing-trip and
    no-timestamp counts, that a replayed snapshot gives `is_duplicate` and 0 new pings (acceptance 2), that a re-sent snapshot with a new header
    gives `n_dup_ping`, that a failed fetch is still recorded, and pruning.
  - The static loader tests check that `dist_m` is strictly increasing and starts and ends at the shape's ends, that `sched_headways`
    equals the configured headway (weekend × 1.5) for all 24 route × day-type pairs, the row counts, and idempotency.

## Deviations from docs (and why)
- **`raw_pings` ≈ 1.40M, not ~800k.** The `.env` service window is 00:00–24:00 (2,880 polls a day, not 2,280), and
  weekday vehicle counts are about 80, not 55. SIMULATOR.md §7 and DATA_MODEL.md already predict about 1.5M for this setting. The
  BUILD_PLAN "~800k" figure is older than that; I left it unchanged.
- **`n_kept`** = pings that passed cleaning (before the repeated-ping check), so `n_missing_trip / n_kept` uses
  one population. The rows actually stored = `n_kept − n_dup_ping`. The docs don't define `n_kept`.
- `PollerState` lives in memory only. After a worker restart, the first fetch is never flagged duplicate; if it was a repeat,
  its pings are still caught by `n_dup_ping`, so nothing is double-counted.

## Known gaps
- The IST hours of today before the worker starts are not backfilled (backfill covers previous dates only, per spec), so
  there is a gap between the backfill's end and the first live poll.
- With `RAW_RETENTION_DAYS=7` and 7 backfill days, the hourly prune starts eating the oldest backfilled day once it is
  older than 7×24 h. This follows the spec; it will matter for step 4's volumes.
- `fetched_at` has 1 s resolution and is the primary key; two fetches in the same second would fail (the loop logs it and continues).
  It can't happen at a 30 s interval.
- Live mode (step 8) is not wired.

## Gate output
```
== ruff
All checks passed!
== pytest
.................................                                        [100%]
33 passed in 11.88s
== web
> tsc --noEmit
> vite build
✓ built in 169ms
GATE: PASS
```

## Real numbers
Worker start log (`make up`, empty `raw_pings`):
```
static GTFS loaded: {'gtfs_routes': 12, 'gtfs_stops': 244, 'gtfs_trips': 3600, 'gtfs_stop_times': 72097, 'gtfs_shapes': 476,
                     'gtfs_calendar': 2, 'route_shapes': 12, 'route_stops': 244, 'sched_headways': 71609}
backfill 2026-12-12: 2880 fetches, 147027 pings stored (7 s)      # Sat
backfill 2026-12-13: 2880 fetches, 147272 pings stored (7 s)      # Sun
backfill 2026-12-14: 2880 fetches, 220368 pings stored (10 s)
backfill 2026-12-15: 2880 fetches, 220019 pings stored (10 s)
backfill 2026-12-16: 2880 fetches, 221234 pings stored (10 s)
backfill 2026-12-17: 2880 fetches, 221134 pings stored (10 s)
backfill 2026-12-18: 2880 fetches, 219039 pings stored (10 s)
backfill of 7 days done in 63 s
fetch http=200 entities=44 kept=44 dup=False
```
Done-when checks:
```
SELECT count(*), now() FROM feed_fetches   →  20166 at 20:06:57 UTC, 20170 at 20:08:58 UTC   (+2 per minute)

 raw_pings | fetches | stale | invalid | dup_ping | missing_trip | dup_snapshots | avg_entities
   1396733 |   20176 | 12561 |    4298 |      469 |        54429 |          1046 |           74
```
After a restart with data present, the worker reloads the static GTFS in under 1 s, skips the backfill and starts polling.
`/api/meta` → `{"data_mode":"simulated","feed_source":"sim",…,"first_service_date":"2026-12-12","holdout_date":"2026-12-18","n_routes":12}`; web → 200.
