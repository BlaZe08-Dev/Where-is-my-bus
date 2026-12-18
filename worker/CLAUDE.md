# worker/ — data pipeline rules

```
simulate.py      gtfs | serve (HTTP .pb on :8090) | backfill (in-process, history)
feed_source.py   FeedSource protocol, HttpFeedSource (sim or OTD URL)
static_loader.py GTFS zip -> gtfs_* tables + route_shapes, route_stops, sched_headways
poller.py        parse -> dedupe by header timestamp -> clean -> COPY raw_pings; one feed_fetches row per fetch
processor.py     run_all(): trip_pings -> stop_passages -> headways -> metrics.* -> eta.build_*
metrics.py       EWT, ghost windows, ping gaps, reliability index, route_summary, feed_hourly
eta.py           segment_obs / segment_times / route_pace + EtaModel (shared with the API)
backtest.py      hold-out day evaluation
run.py           the long-running service loop (docs/ARCHITECTURE.md §2)
```

- `db.py` is the only module that opens connections (psycopg 3). Bulk writes go through
  `db.copy_rows` (COPY). Read into pandas with `db.read_df`.
- Numeric work in Python uses int64 unix seconds; convert at the SQL boundary
  (`EXTRACT(EPOCH FROM ts)::bigint`, `to_timestamp()`). IST logic lives only in `timeutil.py`.
- `geo.py` owns projection: an equirectangular metre projection around `CITY_CENTER` plus
  shapely `project`. No pyproj. PostGIS is for storage and GeoJSON output, not the hot maths.
- The poller behaves identically for every source: sim HTTP, OTD HTTP, or the in-process
  backfill. Only `FeedSource.fetch()` differs.
- Count every dropped ping by reason in `feed_fetches`. Feed Health is built from these counts.
- Trip key fallback: METHODOLOGY §2.3.
- Thresholds come from `config.settings`, never inline: `STALE_S=120`, `PASSAGE_MAX_GAP_S=120`,
  `OFFROUTE_M=150`, `GHOST_WINDOW_S=900`, `MIN_SEGMENT_N=20`, `ETA_RESAMPLES=500`, `MIN_SCORE_HEADWAYS=30`.
- Process trips as numpy arrays: `np.maximum.accumulate` for monotone distance,
  `np.searchsorted` for bracketing pings. No per-ping Python loops over the whole table.
- `run.py` must never die on a bad fetch: log it, record it in `feed_fetches`, continue.
