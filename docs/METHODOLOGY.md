# Methodology

Every number BusTruth shows is defined here. The web Methodology page renders a
plain-language version of this file plus the live back-test numbers. Thresholds are
named constants in `worker/config.py`; the defaults are shown in brackets.

## §0 Principles

1. **The static timetable is not a truth source for punctuality.** Delhi OTD documents
   `stop_times.txt` as a constant-speed estimate. We never label a bus "late" against it.
   We use the static schedule only for: (a) scheduled headways, (b) the service window,
   (c) whether at least one bus should be running at a given time.
2. Reliability is judged on what was **observed**: headways, gaps, coverage.
3. Simple statistics only: percentiles, means, resampling. No ML.
4. Every score carries its sample size. A score from fewer than `MIN_SCORE_HEADWAYS` [30]
   headways is shown greyed out as "not enough data".

## §1 Ingest and cleaning (poller)

Each fetch writes one `feed_fetches` row, whatever happens.

| Step | Rule | Counted in |
|---|---|---|
| Duplicate snapshot | `header.timestamp` equals the previous fetch's `feed_ts`, so mark `is_duplicate=1` and store no pings | `feed_fetches.is_duplicate` |
| Invalid | missing vehicle id; lat/lon is 0; outside `CITY_BBOX` | `n_invalid` |
| Stale | `feed_ts − ping_ts > STALE_S` [120] | `n_stale` |
| Repeated ping | `(vehicle_id, ping_ts)` already stored (`ON CONFLICT DO NOTHING` inserted 0 rows) | `n_dup_ping` |
| Missing trip | kept, but `trip_id` is NULL | `n_missing_trip` |

Pings with no `ping_ts` take `feed_ts` and still count as kept.

## §2 From pings to stop passages (processor)

**2.1 Projection.** Convert lat/lon to local metres (`geo.to_xy`, equirectangular around
`CITY_CENTER`). Project each ping onto its route's shape LineString: `dist_m` =
`line.project(point)`, `offroute_m` = `line.distance(point)`. Drop pings with
`offroute_m > OFFROUTE_M` [150].

**2.2 Monotone distance.** Within a trip, sort by `ping_ts` and apply
`dist_m = cumulative max`. GPS jitter must never move a bus backwards.

**2.3 Trip key.** `trip_key = trip_id` when present. When it's NULL but `route_id` is
present: `trip_key = f"{route_id}:{vehicle_id}:{run}"`. Order that vehicle's pings by time;
`run` increments when the raw projected distance drops by more than 50% of the shape
length, or when the gap between pings exceeds 20 min. Pings with neither id are dropped
(and already counted as missing trip).

**2.4 Passage time.** For each stop *k* on the route with distance `s_k`, find the first
ping index *i* with `dist[i] ≥ s_k` (`np.searchsorted(dist, s_k, 'left')`). If *i* = 0
(the trip was first seen past the stop) or *i* = n (never reached), skip. Otherwise:

```
t_k = t[i-1] + (s_k − d[i-1]) / (d[i] − d[i-1]) · (t[i] − t[i-1])
```

If `t[i] − t[i-1] > PASSAGE_MAX_GAP_S` [120], record a `passage_gaps` row instead.
If `d[i] == d[i-1]`, use `t[i-1]`.

**2.5 Observed headways.** For each (route, stop, service_date), sort passages by
`passed_at`; `headway_s` = the difference to the previous passage. Discard headways under
10 s (the same bus seen twice).

## §3 Metrics

| Metric | Definition | Grain |
|---|---|---|
| Feed freshness | median of `fetched_at − feed_ts` over non-duplicate fetches | hour |
| Duplicate ratio | duplicate fetches / all fetches | hour |
| Ping gap p90 | 90th percentile of consecutive `ping_ts` gaps per vehicle, ignoring gaps > 20 min (the vehicle went out of service) | hour, route |
| Missing trip ID rate | Σ `n_missing_trip` / Σ `n_kept` | hour |
| Stale share / invalid share | Σ `n_stale` (or `n_invalid`) / Σ entities on non-duplicate fetches | hour |
| Excess wait time (EWT) | below | route × hour |
| Ghost rate | below | route × hour, route |
| Bunching share | share of observed headways < 0.5 × the scheduled headway for that hour | route |
| Missing passage rate | `passage_gaps` / (`stop_passages` + `passage_gaps`) | route |

**Ping gap p90:** with 30 s polling, p90 mostly reflects the polling interval; long silences show up in passage_gaps and the missing passage rate instead.

**Feed Health page = freshness, duplicate ratio, ping gap p90, missing trip ID rate**
(the four required checks), plus stale and invalid share.

### EWT

A passenger arriving at random waits on average `E[h²] / (2·E[h])` for headways *h*.

```python
def avg_wait(h):            # seconds
    h = np.asarray(h, float)
    return (h**2).mean() / (2 * h.mean())
```

For each route, service date, IST hour and stop: take the observed headways whose later
bus passed in that hour (need ≥ 3) and the scheduled headways for that stop, day type and
hour (need ≥ 2).

`ewt_stop = avg_wait(observed) − avg_wait(scheduled)`

Route-hour EWT = mean of `ewt_stop`, weighted by the number of observed headways.
Route summary EWT = mean of route-hour EWT, weighted by `n_headways`. EWT can be
negative (better than scheduled); show it as-is.

Plain language: "On average riders wait **X min longer** than the timetable spacing implies."

### Ghost windows

Within a route's scheduled service window for each service date, split time into
`GHOST_WINDOW_S` [900] windows aligned to the clock. `scheduled_active` is the number of
scheduled trips whose first departure ≤ window end and last arrival ≥ window start.
`observed_vehicles` is the number of distinct vehicles with any kept ping whose `route_id`
matches, in the window. **Ghost** if `scheduled_active ≥ 1` and `observed_vehicles = 0`.

`ghost_rate = ghost windows / windows with scheduled_active ≥ 1`

This is deliberately conservative: one visible bus anywhere on the route clears the window.

## §4 Reliability index (0–100)

Computed per route-hour and for the route summary, from that grain's values:

```
P_ewt   = 50 · clip(ewt_s / sched_headway_s, 0, 1)
P_ghost = 30 · clip(ghost_rate / 0.5, 0, 1)
P_gap   = 20 · clip((ping_gap_p90_s − 30) / 150, 0, 1)
reliability_index = clip(100 − P_ewt − P_ghost − P_gap, 0, 100)
```

So: EWT equal to a full scheduled headway costs 50 points; ghost windows in half the
service hours cost 30; a p90 ping gap of 180 s or more costs 20. Labels: **Good** ≥ 80,
**Fair** 60–79, **Poor** < 60. If `n_headways < MIN_SCORE_HEADWAYS`, the index is still
computed but flagged `low_sample: true`. This formula is printed verbatim on the
Methodology page.

## §5 Arrival time as a range (ETA)

Inputs: route, the vehicle's latest trip ping (`ping_ts`, `dist_m`), target stop *S*,
`now`, and optionally `exclude_date` (for back-testing).

1. If `dist_m ≥ s_S − PASSED_STOP_M` [30 m], the bus has passed (a bus at the stop counts as past it),
   so it is not an upcoming arrival.
2. Find the current segment *j*: `s_j ≤ dist_m < s_{j+1}`. Remaining fraction
   `f = (s_{j+1} − dist_m) / (s_{j+1} − s_j)`.
3. For each segment *j … S−1*, choose a pool of travel-time samples (excluding
   `exclude_date`), at the IST hour of `ping_ts` and its day type:
   - **level 0:** that segment's `segment_obs` if n ≥ `MIN_SEGMENT_N` [20];
   - **level 1:** otherwise, route pace (s/m) for that hour × segment length, if n ≥ 20;
   - **level 2:** otherwise, route all-day pace × segment length.
   The prediction's `fallback_level` = the max level used.
4. Draw `ETA_RESAMPLES` [500] samples with the seeded RNG:
   `total = f·T_j + Σ T_{j+1..S−1}`, with segments correlated by a Gaussian copula. Per
   resample draw one `z_trip ~ N(0,1)`; per segment draw `z_seg ~ N(0,1)` and set
   `z = √ρ·z_trip + √(1−ρ)·z_seg`, `u = Φ(z)`, and `T` = the `u`-quantile of that segment's pool
   (`np.quantile`; for levels 1–2, the pace quantile × segment length).
5. `arrival = ping_ts + total`; `eta_s = arrival − now`, clipped at 0.
   Report p10, p50, p90 of `eta_s`.
6. Confidence:
   - **low** if ping age (`now − ping_ts`) > 180 s, or `fallback_level = 2`, or route index < 50;
   - **high** if ping age ≤ 60 s and `fallback_level = 0` and route index ≥ 75;
   - otherwise **medium**.
   For **low**, widen: `p10 −= 0.25·(p50 − p10)`, `p90 += 0.25·(p90 − p50)`.
7. Display: `eta_min = round(p50/60)`, `p10_min = floor(p10/60)`, `p90_min = ceil(p90/60)`.
   Text: "about 6 min (4–9)". **Arriving now:** if `p90_min ≤ 1`, show `eta_min = 0`, `p10_min = 0`,
   `p90_min = 1` and the text "arriving now".

**Estimating ρ** (once per `EtaModel.load`, training data only, so `exclude_date` is left out):
rank each `segment_obs` travel time within its segment-hour pool (percentile rank); join each
trip instance's segment *k* to its segment *k+1*; for every consecutive segment pair with
≥ `MIN_SEGMENT_N` trips take the Spearman correlation of the two ranks; ρ = the mean over pairs,
clipped to [0, 0.9]. ρ is stored on the model and logged. ρ = 0 gives independent draws (v1).
Never tuned on the hold-out day. Remaining limitation: one shared factor for the whole trip,
taken from neighbouring segments only.

## §6 Back-test

- **Hold-out day:** the last *complete* service date (`meta.holdout_date`; in sim mode, the
  last backfilled day, never today's partial day). The ETA engine uses
  `exclude_date = holdout_date`, so it only learns from the other days.
- **Arrivals:** `stop_passages` on the hold-out day with `stop_sequence > 1`. Take a
  deterministic random sample of up to `BACKTEST_MAX_ARRIVALS` [4000].
- **For each horizon** *h* ∈ {5, 10, 15} min: `t = passed_at − 60h`. The vehicle state is
  the latest `trip_pings` row of that trip with `ping_ts ≤ t`. Skip if there is none, if
  `t − ping_ts > 120`, or if it has already passed the stop. Predict with `now = t`.
  `actual_s = passed_at − t`. The route index used for confidence is the mean
  `route_metrics.reliability_index` over the training days (hold-out excluded).
- **Baseline:** `remaining_distance / route_avg_speed`, measured from the last ping, where
  `route_avg_speed` = Σ segment length / Σ travel time over the training `segment_obs`.
- **Report** per horizon and pooled: n, MAE of p50, baseline MAE, **coverage** (share with
  `p10 ≤ actual ≤ p90`; measured coverage 73.9% against an 80% target — below target — over
  n = 9,651 arrivals on hold-out 2026-12-18; arrives within this range about 74% of the time in
  our back-test), and median width (p90 − p10).
- If pooled coverage < 70%, the Methodology page says so in plain words:
  "Our ranges are too narrow. Treat them as optimistic."

## §7 What we never do

- Rank or name drivers. Results are reported at route level only.
- Republish the raw feed.
- Present simulated numbers as real. Simulated runs show a banner on every page.
