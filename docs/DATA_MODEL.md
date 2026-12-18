# Data model

`db/schema.sql` (PostgreSQL 16 + PostGIS 3) is the executable source of truth; this file
explains it. Change both in the same commit. The five tables in developer brief §5
(`raw_pings`, `feed_fetches`, `stop_passages`, `route_metrics`, `segment_times`) keep the
brief's columns exactly; extra columns and tables are marked `-- ext` in the SQL.

## Conventions

- **Timestamps:** `TIMESTAMPTZ` in the DB. In Python, numeric work uses `int64` unix seconds
  (`EXTRACT(EPOCH FROM ts)::bigint` going out, `to_timestamp(x)` coming in). Conversions
  live in `worker/timeutil.py`.
- `service_date` is the **Asia/Kolkata** date. `hour_of_day` is the IST hour (0–23).
  `day_type` is `weekday` (Mon–Fri) or `weekend`.
- **Missing trip id** is NULL, never `''`.
- **The trip key** (METHODOLOGY §2.3) is stored in columns named `trip_id` in `stop_passages`,
  `passage_gaps`, `segment_obs` and `backtest_results` (to keep the brief's column name), and
  as `trip_key` in `trip_pings`. A fallback key looks like `R03:DL1PC1234:2`.
- **A trip instance** is `(trip key, service_date)`: GTFS trip_ids repeat every day, so the processor
  splits a key on ping gaps > 20 min and gives each instance the IST date of its first ping.
- **Geometry:** `geom` columns are `GEOGRAPHY(…, 4326)`, filled on insert
  (`ST_SetSRID(ST_MakePoint(lon, lat), 4326)::geography`). The heavy maths (snapping,
  interpolation) runs in Python with shapely + numpy (DECISIONS D3); PostGIS is used for
  storage, `ST_AsGeoJSON` for the API, and ad-hoc spatial queries.
- **Bulk writes** use psycopg `COPY` (`db.copy_rows`). Never `executemany` over 10k+ rows.

## Tables by stage

| Stage | Table | Written by | Grain | Purpose |
|---|---|---|---|---|
| meta | `meta` | simulate / bootstrap | key | `data_mode` (`simulated`\|`live`), `sim_seed`, `first_service_date`, `holdout_date`, `city_name`, `built_at` |
| static | `gtfs_*` | static_loader | as in GTFS | raw static GTFS; `gtfs_stop_times.departure_s` = seconds after midnight |
| static | `route_shapes` | static_loader | route | one shape per route (the longest), length, LineString |
| static | `route_stops` | static_loader | route × stop_sequence | stop order and `dist_m` along the shape |
| static | `sched_headways` | static_loader | route × stop × day_type × departure | scheduled gaps; **only** for the EWT baseline and ghost expectation |
| ingest | `feed_fetches` | poller | fetch | duplicate flag, latency, source, drop counts by reason |
| ingest | `raw_pings` | poller | vehicle × ping_ts (unique) | cleaned pings |
| process | `trip_pings` | processor | trip_key × ping_ts | pings snapped to the shape, monotone `dist_m` |
| process | `stop_passages` | processor | trip × vehicle × stop × time | interpolated passage time |
| process | `passage_gaps` | processor | trip × service_date × stop_sequence | stops skipped because the ping gap was > 120 s |
| process | `headways` | processor | route × stop × passed_at | observed gap to the previous bus, same service day |
| metrics | `ghost_windows` | processor (metrics) | route × 15-min window | scheduled-active vs observed vehicles |
| metrics | `route_metrics` | processor (metrics) | route × hour_start | EWT, ghost rate, ping gap p90, reliability index |
| metrics | `route_summary` | processor (metrics) | route | whole-window scorecard row |
| metrics | `feed_hourly` | processor (metrics) | hour | Feed Health series |
| eta | `segment_obs` | processor (eta) | one traversal | raw travel times, the resampling pool |
| eta | `segment_times` | processor (eta) | route × segment × hour × day_type | p10/p50/p90 summary |
| eta | `route_pace` | processor (eta) | route × hour (−1 = all day) × day_type | seconds per metre, the ETA fallback |
| backtest | `backtest_results` | backtest | prediction | one row per (arrival, horizon) |
| backtest | `backtest_summary` | backtest | horizon (0 = pooled) | MAE, coverage, baseline MAE, median width |

## Expected volumes (simulated: 5 backfilled days + today)

12 routes, 05:00–24:00, 30 s polling, ~80 active vehicles on weekdays (peak ~117) and ~54 at
weekends (measured in step 2): `feed_fetches` ≈ 14k, `raw_pings` ≈ 850k, `stop_passages` ≈ 150k,
`segment_obs` ≈ 140k, about 1.4× the original ~55-vehicle estimate. A 00:00–24:00 service window
adds about 25% more polls, and more rows again. A full `process` run
should take under 2 minutes. Index on `(route_id, ping_ts)` and `(trip_id, ping_ts)` as in the brief.

## Re-running and retention

Each derived stage runs `TRUNCATE <its tables>` and rebuilds inside one transaction, so it
is idempotent. The worker re-runs `process` every `PROCESS_INTERVAL_S` [600]. The poller
deletes `raw_pings` older than `RAW_RETENTION_DAYS` [7] once an hour.
