# Step 2: synthetic Delhi-style GTFS + GTFS-RT simulator

## Built
- `worker/simulate.py`
  - `build_network(seed)`: 12 routes R01–R12 with profiles good/fair/poor round-robin, 14–24 stops each,
    spacing 450–900 m and turns of ±25°, kept inside `CITY_BBOX` (1 km margin). The shape is the stops plus a ±40 m jittered midpoint.
    Unique three-digit short names. Weekday headway from {6,8,10,12,15} min (weekend ×1.5) and a true base speed per profile.
    The timetable runs at a constant 18 km/h with no dwell. Calendars are `WK` and `WE`.
  - `write_gtfs(net, out)`: `out/gtfs_static/*.txt` (agency, routes, stops, trips, stop_times, shapes, calendar)
    plus `out/gtfs_static.zip`. The agency is "BusTruth Simulated Transit", not a real operator.
  - `build_day_plan(net, d, seed)`: `default_rng([seed, yyyymmdd])`. Dispatch jitter, bunching, cancellations and outages per profile.
    Segment time = length/speed · hour_factor(at the real departure time) · trip_factor · noise. Dwell is U(15,40) s.
    It loops over segments (≤ 23) and is vectorised over trips. Pings every 10 s are interpolated along the shape with one
    shapely call per route, then get 12 m GPS noise. Trips that draw a ping gap lose 2–6 min of pings, and 4% of trips have `send_trip_id=False`.
    Vehicles `DL1PC####` come from a FIFO (round-robin) pool, and a new vehicle is added only when none is free,
    so a vehicle never runs two trips at once. Fault schedule per minute: duplicate probability (4%, 30% in one bad hour)
    and lag (U(8,25) s, one 40-min stretch at U(60,200) s). Truth DataFrame, ghost trip ids, outage list.
  - `snapshot(plan, at_ts, rng)`: header ts = `at_ts − lag`. Active trips are selected with a mask on first/last ping
    and the current ping with `searchsorted`. Faults: 1% stale (3–10 min old), 0.3% lat = lon = 0, empty `trip_id`. A vehicle inside its ping gap is left out.
  - `SimFeedSource(net, seed, truth_dir=None)`: `poll_times`, `fetch` (duplicates return the previous bytes exactly;
    rng = `default_rng([seed, at_ts])`, so the bytes are the same for a given `at_ts`). It caches one day plan and writes
    `<truth_dir>/<date>.csv` when the plan is built.
  - `serve`: `/api/realtime/VehiclePositions.pb` (sleeps the simulated 80–400 ms latency), `/gtfs/static.zip`,
    `/health` → `{"ok", "service_date", "active_vehicles"}`. At startup it writes the GTFS to `DATA_DIR`. Request logging is off so the key is never logged.
- `tests/worker/test_simulate.py`: 6 tests covering every bullet in BUILD_PLAN step 2. It also checks that header timestamps
  repeat only on real duplicates, that no vehicle runs two trips at once, that ghost trips never appear, and that truth arrivals are monotone.

## Deviations from docs (and why)
- **Trips must end inside the service window.** The last departure is at `SERVICE_END − scheduled trip length`. The spec does not say
  what happens at the window end. This keeps each day's plan self-contained, so the live server only needs today's plan.
- **The 40-min high-lag stretch uses one constant lag** (drawn from U(60,200)), not a new draw per poll. With 30 s polls the
  header timestamp then never repeats on a non-duplicate fetch, so the poller's "same header ts = duplicate" rule (METHODOLOGY §1)
  never drops real data. The test checks this.
- `Network` gained a `speed_kmh` field and `DayPlan` gained `ghost_trip_ids`, `outages`, `first_ts`, `last_ts` (allowed by BUILD_PLAN).
  `SimFeedSource.__init__` has an optional `truth_dir` argument (default None, so tests write nothing). It also has a public `plan(d)`.

## Known gaps
- **Weekday vehicle counts are higher than the "~40–60" in BUILD_PLAN/SIMULATOR §7.** The spec's own parameters (headways 6–15 min,
  trips of about 55 min with dwell and hour factors) give a weekday median of 80 and a peak of 117 (one day, 30 s polls). Weekends give a median of 54
  and a peak of 75. I did not change the spec constants. Weekday backfill volume will be about 1.4× the §7 estimate.
- Trips still running when the IST date changes stop appearing at midnight (the next day's plan takes over).
- `backfill` is still `NotImplementedError` (step 3).
- The service window in this `.env` appears to be 00:00–24:00 (buses at 01:00). I could not read `.env` to confirm.

## Gate output
```
== ruff
All checks passed!
== pytest
..........................                                               [100%]
26 passed in 7.89s
== web
> tsc --noEmit
vite v8.4.4 building client environment for production...
✓ 30 modules transformed.
dist/assets/index-D3y6yQU-.js   259.13 kB │ gzip: 82.14 kB
✓ built in 117ms
GATE: PASS
```

## Real numbers
```
build_network: 0.13 s, 3600 static trips (WK + WE), 72,097 stop_times
build_day_plan 2026-12-17 (Thu): 1.08 s, 2078 running trips, 81 ghosts; full day of 30 s polls fetched in 1.9 s
  duplicate share 5.1%, missing trip_id share 4.2% of entities, 748 entities at lat=lon=0
  vehicles per snapshot p10/p50/p90 = 65/80/113
build_day_plan 2026-12-19 (Sat): 0.70 s, 1382 running trips, 59 ghosts
  duplicate share 5.2%, missing trip_id 3.9%, vehicles p10/p50/p90 = 42/54/72
make ps: api, db (healthy), sim, web, worker: all Up; web http 200
curl :8090/health -> {"ok": true, "service_date": "2026-12-19", "active_vehicles": 45}
make dump -> header.timestamp=1797622154 entities=45
  vehicle=DL1PC1001 trip='R01_WE_0012' route=R01 ts=1797622150 lat=28.61179 lon=77.09872
curl :8090/gtfs/static.zip -> 200, 461,342 bytes
/data/sim_truth/2026-12-19.csv -> 27,639 lines
```
