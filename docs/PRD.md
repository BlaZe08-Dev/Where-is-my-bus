# BusTruth — product requirements

## 1. Problem

Indian cities now publish real-time bus feeds (Delhi OTD since 2018; BMTC and BMRCL
have opened GTFS data). Apps turn these feeds into a single arrival number, but nobody
publicly audits how trustworthy the feeds are. Early Delhi users reported duplicate
entries, and the feed was taken down in 2019 to fix bugs. A 2024 study of three routes in
an Indian metro found app users waited about as long as non-users.

**Pitch:** Tracking apps tell you when the bus will come. BusTruth tells you how much to believe it.

## 2. Users

| User | Need | Screen |
|---|---|---|
| Daily rider | Should I trust the app's time, and how much slack should I allow? | Stop ETA, route detail |
| Journalist / researcher / civic group | Evidence of which routes and feeds perform badly | Scorecards, Feed Health, Methodology |
| Transport agency (future) | A free monitor of its own feed quality | Feed Health |

## 3. In scope (overnight MVP)

- One city. Simulated replay by default; a real OTD poller behind a flag.
- Ingest GTFS-RT VehiclePositions + static GTFS.
- Clean: duplicate snapshots, stale pings, invalid positions, repeated pings, missing trip ids.
- Per-route reliability: EWT, ghost-window rate, ping gaps, bunching, a 0–100 index.
- Arrival time as a p10–p90 range from historical segment travel times.
- A back-test of those ranges on a held-out day, with coverage and MAE shown publicly.
- Web app: route scorecards, route detail, stop ETA, feed health, methodology.

## 4. Out of scope

Ticketing, payments, trip planning, ML models, multi-city, rider accounts and check-ins,
a native mobile app (a responsive web app is enough), naming drivers.
Multi-city means a feed per city plus a city config. The architecture supports it; only Delhi has an open feed today.

## 5. Success criteria

1. A working demo for one city with **≥ 10 routes scored**, each with a visible sample size.
2. Back-tested ETA ranges: p10–p90 coverage measured and displayed (measured coverage 73.7% against an 80% target, below target; n = 9,667 arrivals on hold-out 2026-12-18 — arrives within this range about 74% of the time in our back-test).
3. A public Feed Health page with **≥ 4 checks** (freshness, duplicates, missing trip ids,
   ping gaps) and 24 h charts.
4. All acceptance criteria in `TESTING.md` §1 pass.

## 6. Prior art (reuse methods, don't copy code without checking licences)

| Repo | Use it for |
|---|---|
| yesid-dev/transit | metric definitions, pipeline layout |
| aminamos/ghost-bus-tracker | ghost-bus logic |
| ets-reliability (Edmonton) | headway and on-time calculations |
| gtfs-zone/gtfs-zone-rt-accuracy | prediction-accuracy scoring |

No Indian-city version was found.

## 7. Demo script (2 minutes)

1. **Problem (20 s):** "Your app says 4 minutes. Is that true?" Open a stop on a Poor route
   and show the range "about 6 min (3–12)" with low confidence.
2. **Feed Health (20 s):** duplicates and ping gaps on the 24 h charts.
3. **Scorecards (30 s):** sort by reliability, open the worst route, show bunching in the
   headway histogram and the red hours on the heatmap.
4. **ETA range (30 s):** a stop on a Good route with a tight range, then the back-test
   coverage on the Methodology page.
5. **My commute (Geniffy, 30 s):** Stop ETA → My commute: type "867 from Civil Lines around 8:10 on weekdays",
   save; see the route's score and range first with the "Remembered by Geniffy" source line; then ask
   "What do you remember about me?".
6. **Close (20 s):** "Open feeds exist. We make them accountable." Any GTFS-RT city plugs in;
   today's demo is on a synthetic network because the OTD key is pending (say this plainly).

## 8. Risks

| Risk | Mitigation |
|---|---|
| OTD key slow or denied | simulator is the default; say which data is real |
| Feed down or changed | replay mode; the same code path |
| Static times inaccurate | never judge lateness against stop_times (METHODOLOGY §0) |
| Missing trip ids | measured on Feed Health; route-level fallback trip key |
| Too little history for ETA | fallback levels + "low confidence" label |
| OTD terms of use | read before publishing; never republish raw feeds |
| Agencies push back on "worst routes" | publish methodology and sample sizes; route level only |

## 9. Open questions (live mode only)

1. Is the OTD real-time feed live today; which fleets are included?
2. Real update interval; key approval time?
3. What fraction of pings carry a trip_id?
4. What do the OTD terms allow for a public dashboard?
5. Is there a BMTC real-time feed as a fallback?
6. Licences of the prior-art repos.
