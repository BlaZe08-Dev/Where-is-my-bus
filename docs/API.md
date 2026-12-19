# API contract

Base path `/api`. JSON only. FastAPI serves auto-docs at `/docs`.
`api/schemas.py` (Pydantic) and `web/src/types.ts` must match this file exactly.

Conventions:
- Timestamps are ISO-8601 strings in IST, e.g. `"2026-12-18T18:41:10+05:30"`.
- Durations are numbers whose field name ends in `_s` (seconds) or `_min` (minutes).
- Rates are 0–1 floats. `reliability_index` is 0–100 (one decimal place).
- `label` ∈ `"Good" | "Fair" | "Poor"`. `confidence` ∈ `"high" | "medium" | "low"`.
- Errors: `404 {"detail": "route not found"}`; `422` for bad query params (FastAPI default).
- Heavy reads are cached for 30 s.

---

## GET /api/meta

```json
{
  "data_mode": "simulated",
  "city_name": "Delhi (synthetic network)",
  "now": "2026-12-18T21:26:00+05:30",
  "first_service_date": "2026-12-11",
  "holdout_date": "2026-12-17",
  "feed_source": "sim",
  "n_routes": 12,
  "built_at": "2026-12-18T21:20:04+05:30",
  "map_center": [28.6139, 77.2090]
}
```
`now` is the wall clock (both modes). `map_center` is `[lat, lon]` of the network centre
(`config.CITY_CENTER`); the Stop ETA page uses it as the demo location. `data_mode` is `"simulated"` or `"live"`; `feed_source` is `"sim"` or `"otd"`.
The UI uses this to label every page (step 8).

## GET /api/routes

Query: `sort` ∈ `reliability_index` (default) | `ewt_s` | `ghost_rate` | `route_id`;
`order` ∈ `asc` (default for reliability_index) | `desc`; `min_samples` (int, default 0)
filters on `n_headways`.

```json
{
  "generated_at": "2026-12-18T21:26:00+05:30",
  "routes": [
    {
      "route_id": "R06",
      "short_name": "534",
      "long_name": "Anand Vihar ISBT - Mehrauli",
      "reliability_index": 48.3,
      "label": "Poor",
      "low_sample": false,
      "ewt_s": 312.0,
      "ghost_rate": 0.11,
      "ping_gap_p90_s": 64.0,
      "bunching_share": 0.27,
      "sched_headway_s": 600,
      "mean_headway_s": 655.0,
      "n_headways": 2140,
      "n_passages": 2391,
      "n_days": 5,
      "last_updated": "2026-12-18T21:25:30+05:30"
    }
  ]
}
```

## GET /api/routes/{route_id}

```json
{
  "route": { "...": "same object as one item of /api/routes" },
  "summary_text": [
    "Buses on this route often arrive in bunches: 27% of gaps are under half the timetable spacing.",
    "Riders wait about 5 min longer than the timetable spacing implies.",
    "In 11% of 15-minute windows no bus was visible at all."
  ],
  "shape": { "type": "LineString", "coordinates": [[77.2090, 28.6139], [77.2101, 28.6150]] },
  "stops": [
    { "stop_id": "S0601", "name": "Anand Vihar ISBT", "sequence": 1, "lat": 28.6469, "lon": 77.3160, "dist_m": 0.0 }
  ],
  "vehicles": [
    { "vehicle_id": "DL1PC5678", "trip_key": "R06_T034", "lat": 28.62, "lon": 77.25,
      "last_ping": "2026-12-18T21:25:41+05:30", "last_ping_age_s": 19 }
  ],
  "headway_histogram": {
    "bin_width_s": 120,
    "sched_headway_s": 600,
    "bins": [ { "start_s": 0, "count": 120 }, { "start_s": 120, "count": 95 } ]
  }
}
```
`vehicles`: latest trip ping per vehicle on this route within 5 min before `now`.
`summary_text`: 2–4 plain-language sentences generated from the metrics (rules in FRONTEND.md §Copy).
Histogram: observed headways, all stops, all days, bins up to 3× `sched_headway_s`; the last bin is open-ended.

## GET /api/routes/{route_id}/hourly

Reliability heatmap: the mean over service days of the same day type.

```json
{
  "route_id": "R06",
  "day_types": {
    "weekday": [ { "hour": 6, "reliability_index": 71.2, "ewt_s": 140.0, "ghost_rate": 0.0,
                   "ping_gap_p90_s": 41.0, "n_headways": 88 } ],
    "weekend": [ ]
  }
}
```
Hours 6–21. A missing hour means no service data (the UI shows a grey cell).

## GET /api/stops?q=anand

Search by stop name (case-insensitive substring) or exact stop id. At most 20 results.

```json
{ "stops": [ { "stop_id": "S0601", "name": "Anand Vihar ISBT", "lat": 28.6469, "lon": 77.3160,
               "routes": ["R06", "R02"] } ] }
```

## GET /api/stops/nearby?lat=28.6139&lon=77.2090&radius_m=800

Stops within `radius_m` metres of the point, nearest first, at most 15. `radius_m` defaults to
800; `1 ≤ radius_m ≤ 3000`, otherwise 422. Uses PostGIS `ST_DWithin(gtfs_stops.geom, point, radius_m)`
(geography, so metres) and `ST_Distance` for `distance_m`.

```json
{
  "center": { "lat": 28.6139, "lon": 77.2090 },
  "stops": [
    {
      "stop_id": "S0601", "name": "Anand Vihar ISBT", "lat": 28.6469, "lon": 77.3160,
      "distance_m": 240, "routes": ["R06", "R02"],
      "next": [
        { "route_short_name": "534", "eta_min": 6, "p10_min": 4, "p90_min": 9, "confidence": "medium" }
      ]
    }
  ]
}
```
`next` holds at most 2 upcoming arrivals per stop, built from the same `EtaModel` and filters
as `/api/stops/{stop_id}/eta` (the first 2 of its `arrivals`); it may be empty. `distance_m`
is a whole number. "Arriving now" buses appear here as `eta_min 0, p10_min 0, p90_min 1`, like in
`/api/stops/{stop_id}/eta`. Coordinates outside `CITY_BBOX` (including invalid lat/lon) return
`200` with `"stops": []`, not an error; `center` echoes the request.

## GET /api/stops/{stop_id}/eta

```json
{
  "stop_id": "S0601",
  "stop_name": "Anand Vihar ISBT",
  "generated_at": "2026-12-18T21:26:00+05:30",
  "arrivals": [
    {
      "route_id": "R06", "route_short_name": "534", "vehicle_id": "DL1PC5678",
      "eta_min": 6, "p10_min": 4, "p90_min": 9,
      "confidence": "medium", "fallback_level": 0,
      "last_ping_age_s": 18,
      "text": "about 6 min (4-9)"
    }
  ]
}
```
Upcoming buses only, sorted by `eta_min`, at most 8, and only those with `p50 ≤ 60 min`. A bus counts as
past the stop once its `dist_m ≥ stop.dist_m − 30 m` (`PASSED_STOP_M`), so a bus standing at the stop is
not listed. **Arriving now:** when `p90_min ≤ 1`, the arrival is sent as `eta_min 0, p10_min 0, p90_min 1`
with `"text": "arriving now"`. The invariant `p10_min ≤ eta_min ≤ p90_min` always holds.

## GET /api/feed/health

The last 24 h before `now`.

```json
{
  "window_start": "2026-12-17T21:26:00+05:30",
  "window_end": "2026-12-18T21:26:00+05:30",
  "checks": [
    { "key": "freshness", "label": "Feed freshness", "value": 22.0, "unit": "s",
      "status": "ok", "threshold_text": "OK under 30 s, warning under 90 s",
      "plain": "The feed is usually 22 seconds behind real time." },
    { "key": "duplicate_ratio", "label": "Duplicate snapshots", "value": 0.06, "unit": "ratio",
      "status": "warn", "threshold_text": "OK under 2%, warning under 10%",
      "plain": "6% of fetches returned the same snapshot as the previous one." },
    { "key": "ping_gap_p90", "label": "Ping gaps (p90)", "value": 58.0, "unit": "s", "status": "warn",
      "threshold_text": "OK under 45 s, warning under 120 s", "plain": "..." },
    { "key": "missing_trip_rate", "label": "Missing trip IDs", "value": 0.04, "unit": "ratio", "status": "warn",
      "threshold_text": "OK under 2%, warning under 10%", "plain": "..." },
    { "key": "stale_share", "label": "Stale positions", "value": 0.01, "unit": "ratio", "status": "ok",
      "threshold_text": "OK under 2%, warning under 10%", "plain": "..." },
    { "key": "invalid_share", "label": "Invalid positions", "value": 0.004, "unit": "ratio", "status": "ok",
      "threshold_text": "OK under 1%, warning under 5%", "plain": "..." }
  ],
  "series": [
    { "hour_start": "2026-12-18T06:00:00+05:30", "n_fetches": 120,
      "freshness_median_s": 21.0, "duplicate_ratio": 0.05, "ping_gap_p90_s": 55.0,
      "missing_trip_rate": 0.03, "stale_share": 0.01, "invalid_share": 0.003 }
  ],
  "totals": { "n_fetches": 1920, "n_duplicate_fetches": 110, "n_kept": 101233,
              "n_stale": 980, "n_invalid": 402, "n_dup_ping": 3311 }
}
```
Status: value ≤ ok-threshold → `ok`, ≤ warn-threshold → `warn`, else `bad`. The thresholds
live in `api/queries.py::HEALTH_THRESHOLDS` and are the ones in `threshold_text`.

## GET /api/backtest

```json
{
  "holdout_date": "2026-12-17",
  "target_coverage": 0.8,
  "pooled":   { "horizon_min": 0,  "n": 9120, "mae_s": 71.0, "baseline_mae_s": 118.0, "coverage": 0.77, "median_width_s": 260.0 },
  "horizons": [
              { "horizon_min": 5,  "n": 3100, "mae_s": 38.0, "baseline_mae_s": 61.0,  "coverage": 0.81, "median_width_s": 140.0 }
  ],
  "verdict_text": "Our 10th-90th percentile range contained the real arrival 77% of the time (target 80%). Our central estimate was 40% closer than a simple distance-over-speed guess."
}
```
If the back-test hasn't run yet: `404 {"detail": "backtest not run"}`.

## /api/me/*: My commute (Geniffy, step 9)
`rider_id` is a UUID made by the browser (anything else → 422). Memories live in the Geniffy space
`bustruth-rider-<uuid>`. With no `GENIFFY_API_KEY` every endpoint returns `503 {"detail": "My commute is off: no Geniffy key set"}`;
any Geniffy error (rate limit, usage limit, auth, connection) returns `503` with a short plain message. Never 500.

- `POST /api/me/commute` body `{"rider_id", "text"}` (text 1–300 chars) → `{"saved": true}`. Stored with label `commute`.
- `GET /api/me/commute?rider_id=` → search("my bus route, stop and time", limit 5), top memory only:
```json
{ "memory_text": "867 from Civil Lines around 8:10 on weekdays",
  "source_line": "867 from Civil Lines around 8:10 on weekdays [note, 2026-10-05]",
  "route": { "…": "same object as one item of /api/routes" },
  "stop": { "stop_id": "S0601", "name": "Civil Lines Community Centre" },
  "arrivals": [ "first 3 Arrival objects of /api/stops/{stop}/eta whose route_id is the matched route" ],
  "hint": null }
```
  Matching is plain string matching, no LLM. Route: whole-word, case-insensitive `route_short_name` in the text (longest wins).
  Stop: for each stop, the longest leading run of its name's words found as a phrase in the text (≥ 2 words, or the whole
  name); stops on the matched route win, then the longer match, then the earliest on the route. No match → that field is
  `null` and `hint` says why, e.g. `"Couldn't find route 867 in our network"`. No memory yet → all null, `arrivals: []`.
- `POST /api/me/ask` body `{"rider_id", "question"}` → `{"answer": str|null, "message": str|null}` (Geniffy `ask`).
- `DELETE /api/me?rider_id=` → `{"forgotten": true}` (Geniffy `forget_space`).
