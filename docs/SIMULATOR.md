# Simulator (`worker/simulate.py`)

Why it exists: the Delhi OTD key may not arrive in time, and ETA ranges need days of
history we can't collect overnight. The simulator produces **a small static GTFS feed plus
a live GTFS-RT `VehiclePositions.pb` endpoint with known, injected faults**. The poller
reads it over HTTP exactly as it would read OTD; switching to OTD is a change of base URL
and key (step 8). Every page says which data is simulated.

Determinism: the network comes from `default_rng(SIM_SEED)` [42]. Each service day's plan
comes from `default_rng([SIM_SEED, yyyymmdd])`, so any date can be regenerated identically,
whether it's backfilled or served live.

## 1. Synthetic network

| Item | Value |
|---|---|
| City box | lat 28.45–28.80, lon 76.95–77.35 (`CITY_BBOX`); centre 28.6139, 77.2090 |
| Routes | **12** (`SIM_ROUTES`), ids `R01`…`R12`, three-digit short names (e.g. `534`), one direction each (OTD splits onward and return into separate routes) |
| Stops per route | 14–24, spacing 450–900 m, heading changes ±25° per stop, kept inside the box |
| Stop names | `"<Locality> <Stop type>"` from fixed lists (e.g. "Lajpat Nagar Market", "Saket Metro Gate 2"); ids `S<route><seq>` like `S0703`; not shared between routes |
| Shape | stop coordinates plus one jittered midpoint (±40 m) between each pair |
| Service | `SIM_SERVICE_START`–`SIM_SERVICE_END` IST [05:00–24:00]. Set 00:00–24:00 to demo at 2 am |
| Headways | weekday per route from {6, 8, 10, 12, 15} min; weekend ×1.5 |
| Schedule times | constant 18 km/h, no dwell: deliberately reproduces OTD's "rough estimate" caveat |
| Calendar | `WK` (Mon–Fri), `WE` (Sat–Sun) |
| Output | `data/gtfs_static/*.txt` and `data/gtfs_static.zip` (agency, routes, stops, trips, stop_times, shapes, calendar) |

## 2. Route quality profiles (ground truth)

| Profile | Routes | Dispatch jitter σ | Bunching | Ghost trips | Route blackouts | Ping-gap chance per trip | Base speed |
|---|---|---|---|---|---|---|---|
| good | R01, R04, R07, R10 | 30 s | none | none | none | 3% | 20–22 km/h |
| fair | R02, R05, R08, R11 | 120 s | 5% of trips start +0.5×headway late | 3% of trips cancelled | 50% chance of one 20–40 min blackout a day | 8% | 16–19 km/h |
| poor | R03, R06, R09, R12 | 300 s | 25% of trips start +0.7×headway late | 6% cancelled | 1–2 blackouts a day of 30–75 min | 35% | 13–16 km/h |

Cancelled trips stay in the static schedule but never appear in the feed: these are the
**ghost trips**. A **route blackout** is a stretch when *no* vehicle on the route appears in the
feed (the fleet's GPS goes dark): buses keep running (ground truth keeps them), but every
ping of that route inside the window is dropped. Blackout starts are uniform over the service window.

## 3. True vehicle motion

- Segment time = `length / speed · hour_factor · trip_factor · noise`
  - `hour_factor`: 05–07 0.85, 08–10 1.45, 11–16 1.10, 17–20 1.55, 21–23 0.95
  - `trip_factor` ~ lognormal(0, 0.10), shared by all segments of one trip (the correlation
    that independent ETA resampling ignores, on purpose)
  - `noise` ~ lognormal(0, 0.15) per segment
- Dwell per stop: U(15, 40) s.
- Vehicles `DL1PC####`: a pool of `ceil(trip_duration / headway) + 2` per route, reused round-robin.
- A position every 10 s while running; GPS noise σ = 12 m.
- Ground truth for every simulated day goes to `data/sim_truth/<date>.csv`
  (`trip_id, vehicle_id, stop_id, stop_sequence, true_arrival_ts`). Tests use it to check
  passage interpolation (`|interpolated − truth|` median < 15 s).

## 4. Injected feed faults

| Fault | Rule | Should show up in |
|---|---|---|
| Duplicate snapshot | 4% of requests; 30% during one random "bad hour" per day. Returns the previous snapshot byte-for-byte (same header timestamp) | duplicate ratio |
| Feed lag | `header.timestamp = T − lag`, lag U(8, 25) s; one 40-min stretch per day at U(60, 200) s | freshness |
| Stale vehicle | 1% of entities report a position 3–10 min old | stale share |
| Ping gap | per-trip chance by profile: one silence of 2–6 min | ping gap p90, passage_gaps |
| Missing trip id | 4% of trips (fixed per trip) send `trip_id = ""` but keep `route_id` | missing trip ID rate, trip-key fallback |
| Invalid position | 0.3% of entities have lat = lon = 0 | invalid share |
| Ghost trips | §2: cancelled trips never appear | ghost rate |
| Route blackout | §2: no vehicle of the route in the feed for 30–75 min (poor, 1–2/day) or 20–40 min (fair, 50% of days) | ghost rate, missing passages |

## 5. Two ways to run it

**Serve (live):** `python -m worker.simulate serve --port 8090` (the `sim` compose service).

| Path | Returns |
|---|---|
| `GET /api/realtime/VehiclePositions.pb?key=<any>` | current snapshot at wall-clock time, `application/x-protobuf` (same path as OTD, so the poller only swaps the base URL) |
| `GET /gtfs/static.zip` | the static GTFS zip |
| `GET /health` | `{"ok": true, "service_date": "...", "active_vehicles": 54}` |

The current day's plan is built lazily on the first request of the day and cached.
Response latency gets an artificial U(80, 400) ms.

**Backfill (history):** `python -m worker.simulate backfill --days 7` (run once by the
worker on an empty DB). For each of the previous 7 dates it builds the plan, generates a poll
every 30 s across service hours, and calls `poller.ingest_fetch(conn, source, state, at_ts)`
**in-process** with `SimFeedSource`: the same parse/clean/store code, but without HTTP or
waiting. Then it sets `meta.holdout_date` = yesterday and `meta.data_mode = simulated`.

Both modes use one class, so the bytes are identical:

```python
class SimFeedSource(FeedSource):
    def __init__(self, net: Network, seed: int): ...
    def poll_times(self, d: date) -> list[int]          # unix seconds, every POLL_INTERVAL_S
    def fetch(self, at_ts: int | None = None) -> FetchResult  # None = wall clock now
```

## 6. Other interfaces (keep these signatures)

```python
@dataclass
class Network:
    routes: pd.DataFrame; stops: pd.DataFrame; trips: pd.DataFrame
    stop_times: pd.DataFrame; shapes: pd.DataFrame; calendar: pd.DataFrame
    profiles: dict[str, str]                   # route_id -> good | fair | poor

def build_network(seed: int) -> Network
def write_gtfs(net: Network, out_dir: Path) -> Path           # returns the zip path
def build_day_plan(net: Network, d: date, seed: int) -> DayPlan   # per-trip ping arrays + faults
def snapshot(plan: DayPlan, at_ts: int, rng) -> bytes           # FeedMessage for time at_ts
def main(argv=None) -> None   # subcommands: gtfs | serve | backfill
```

`DayPlan` holds, per trip: `trip_id`, `route_id`, `vehicle_id`, `send_trip_id: bool`, and
numpy arrays `t` (int64), `lat`, `lon` for every 10 s ping, plus the day's fault schedule.
`snapshot()` picks the active trips with `searchsorted` on `t`. No per-ping Python loops.

## 7. Performance budget

Measured in step 2 (seed 42, 05:00–24:00, 30 s polls): about **80 vehicles per snapshot on weekdays
(median, peak ~117 at 18–20h) and ~54 on weekends**. That comes from the headways and speeds above,
which are kept on purpose. 7 backfill days × ~2,280 polls × ~70 vehicles on average ≈ **1.2M entities**,
about 1.4× the original 880k estimate. A 00:00–24:00 service window (the late-night demo
setting) adds ~600 polls a day (2,880 instead of 2,280), and the night hours still run about 65–70 weekday vehicles,
so expect about 1.5M entities. Precompute each trip's
timeline once per day. Build snapshots with the protobuf bindings and batch-insert via COPY.
Target: backfill + first `process` run finish in under 4 minutes.

## 8. Switching to real data (step 8)

Set `OTD_KEY` (and `OTD_BASE_URL`, default `https://otd.delhi.gov.in`) in `.env`, then
`DATA_MODE=live`. The worker then:
1. loads the OTD static GTFS (`OTD_STATIC_GTFS_URL` or a local zip at `OTD_STATIC_GTFS_PATH`)
   into a fresh database (sim and live data never mix in one DB: use `make reset-live`);
2. polls `${OTD_BASE_URL}/api/realtime/VehiclePositions.pb?key=${OTD_KEY}` every `POLL_INTERVAL_S`;
3. sets `meta.data_mode = live`, `feed_fetches.source = 'otd'`.

If `DATA_MODE=live` but `OTD_KEY` is empty, the worker logs an error and refuses to start.
It never silently falls back to sim.
