# Progress

Claude Code updates this file at the end of every step. Newest notes at the bottom.

## Steps

- [x] 0 Initialise git, first commit
- [x] 1 Repo layout, compose (db, sim, worker, api, web), .env.example, schema, scaffold
- [x] 2 Simulator: synthetic GTFS + faulty GTFS-RT `.pb` server
- [x] 3 Static loader, poller (dedupe, drop logging), 7-day backfill
- [x] 4 Processor: passages, EWT, ghost rate, ping gaps, reliability index, segment times
- [x] 5 ETA ranges + back-test (MAE, coverage, naive baseline)
- [x] 6 FastAPI endpoints per docs/API.md
- [x] 7 Frontend: scorecards, route detail, stop ETA, feed health, methodology
- [x] 8 Live OTD switch + simulated/live labelling
- [x] 9 My commute with Geniffy (required by Studio1)

## Acceptance criteria (docs/TESTING.md §1)

- [ ] 1 Poller 24 h unattended, every fetch logged
- [x] 2 Duplicate fetches detected, not double-counted
- [x] 3 ≥ 10 routes scored with a visible sample size
- [x] 4 EWT unit test vs hand calculation
- [x] 5 Ghost logic: 0 continuous, high with outage
- [x] 6 ETA p10 ≤ p50 ≤ p90
- [x] 7 Back-test coverage + MAE on Methodology page
- [x] 8 Feed Health ≥ 4 checks with 24 h charts
- [x] 9 Phone-sized screen + last-updated times
- [x] 10 README one-command start

## Real numbers (fill in from actual runs, never estimate)

| Metric | Value | From step |
|---|---|---|
| raw_pings after backfill | 1,396,181 (7 days, 00:00–24:00 window) | 3 |
| routes scored | 12 (good avg 94.2, poor avg 83.2; process 34.7 s) | 4 |
| back-test pooled coverage | v1 0.682 → v2 0.739 (copula ρ 0.165; n 9,651, hold-out 2026-12-18) | 5, 5b |
| back-test pooled MAE (s) / baseline MAE (s) | v1 55.4 / 113.7 → v2 55.3 / 113.7 | 5, 5b |
| `/api/stops/{id}/eta` warm latency | 7–8 ms (S0612, 5 arrivals) | 6 |
| web bundle | 1.82 MB JS (515 kB gzip) + 525 kB map worker | 7 |

## Notes

- Step 1 (2026-12-19): compose + web scaffold + sim /health. db init scripts needed chmod a+r (see STEP-1.md). Gate PASS.
- Step 2 (2026-12-19): simulator serves .pb + static zip + truth CSVs. make dump: 45 vehicles (Sat 01:00 IST). Weekday median 80 vehicles, above the ~40–60 estimate (see STEP-2.md). Gate PASS.
- Step 3 (2026-12-19): static loader + poller + backfill. 7 days in 63 s, 1.40M raw_pings (00:00–24:00 window, above BUILD_PLAN's ~800k; see STEP-3.md). All 5 drop/dup sums > 0, +2 fetches/min. Gate PASS.
- Step 4 (2026-12-19): processor + metrics + segment data. 12 routes scored, good > poor, process 35 s. Trip instance = (trip key, service_date); passage_gaps PK gains service_date (needs make reset). Ghost rates near 0 by spec (see STEP-4.md). Gate PASS.
- Sim tuning (2026-12-19): route blackouts (poor 1–2/day of 30–75 min, fair 50% chance of one of 20–40 min), poor bunching 25% at +0.7×hw, σ 300 s, ping-gap chance 35%. Index avg good 94.1 / fair 87.5 / poor 78.8: target (≥85 / 65–85 / <65) NOT met for fair and poor; formula unchanged. Gate PASS.
- Sim tuning 2 (2026-12-19): poor 3–5 blackouts/day of 45–90 min + 40% bunching at +0.8×hw; fair 1 blackout/day of 20–40 min + 15% bunching at +0.6×hw. Index avg good 94.1 / fair 85.7 / poor 65.0 (target ~met). METHODOLOGY §3 gets the ping-gap-p90 polling note. Gate PASS. No further tuning rounds.
- Step 5 (2026-12-19): EtaModel (resampling, fallback 0/1/2, confidence) + hold-out back-test. Pooled n 9,651, coverage 0.682 (< 0.70: ranges too narrow, as METHODOLOGY §5 predicts), MAE 55 s vs baseline 114 s. Back-test runs at start-up + 03:00 IST. Gate PASS.
- Step 5b (2026-12-19): Gaussian-copula segment draws (D13), ρ = 0.165 from training days; back-test route index excludes the hold-out day. Pooled coverage 0.683 → 0.739, MAE unchanged. Gate PASS.
- Step 6 (2026-12-19): all 9 API.md endpoints from real tables, 30 s cache, map_center + nearby types. ETA 7–8 ms warm. Live vehicle state is the latest raw ping snapped on the fly (no trip_pings top-up); API tests use two_days (see STEP-6.md). Gate PASS.
- Step 6b (2026-12-19): "arriving now" when p90_min ≤ 1; bus within 30 m of a stop counts as past (PASSED_STOP_M). METHODOLOGY §5 + API.md updated; BUILD_PLAN step 8 gets the trip_id→route_id fallback. Back-test unchanged. Gate PASS.
- Step 7 (2026-12-19): 5 pages on the real API, checked at 375/1280 px in headless Chromium. MapLibre v6 worker fixed via setWorkerUrl; no-WebGL fallback. CARTO tiles now return "API KEY REQUIRED" placeholders: needs a decision (see STEP-7.md). No mocks (API exists). Gate PASS.
- Step 8 (2026-12-19): live branch (refuses without OTD_KEY or on a sim DB), trip_id→route_id at ingest, DataModeBanner + route Source line. Tested with a stub OTD server; no real key. Acceptance 1 (24 h soak) and 10 (fresh clone) still open (see STEP-8.md). Gate PASS.
- Acceptance 10 (2026-12-19, run by the user): a fresh clone with `-p btfresh` backfilled 7 days in 69 s; back-test reproduced coverage 0.737, MAE 55.3 s vs 113.3 s baseline.
- Step 9 (2026-12-19): "My commute" via Geniffy 0.9.0 (`/api/me/*`, MyCommute card, D14). Tested with Geniffy mocked; not run against the real service (no key). See STEP-9.md.
- Step 10 (2026-12-19): Render deploy (all-in-one): Dockerfile.render, worker/cloud.py, render.yaml, SPA serving. processor trip_pings/passages now per route (peak 342 MiB under --memory=512m).
