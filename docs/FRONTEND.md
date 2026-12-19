# Frontend spec

Vite + React + TypeScript. Routes (react-router-dom):

| Path | Page file | Priority |
|---|---|---|
| `/` | `pages/Scorecards.tsx` | Must |
| `/routes/:routeId` | `pages/RouteDetail.tsx` | Must |
| `/stops` and `/stops/:stopId` | `pages/StopEta.tsx` | Must |
| `/health` | `pages/FeedHealth.tsx` | Must |
| `/methodology` | `pages/Methodology.tsx` | Must |

## Layout

- `components/Layout.tsx`: top bar (logo "BusTruth", nav links), `DataModeBanner`, content,
  footer ("Data: synthetic network, seed 42 · Methodology").
- `components/DataModeBanner.tsx` (was `SimBanner` until step 8): green "Live data from Delhi OTD." when `meta.data_mode === "live"`, otherwise a yellow strip, "Simulated data. Numbers show how BusTruth
  works, not how Delhi's buses perform."
- `components/Updated.tsx`: "Updated 21:26:00" from `generated_at`; it refetches every 30 s
  on live views (Route detail vehicles, Stop ETA).

## Screens

### Scorecards (`/`)
- Table: Route (short name + long name), Reliability (`ScoreBadge`), Extra wait (EWT in min),
  Ghost windows (%), Bunching (%), Sample (`n_headways` headways · `n_days` days).
- Sort by clicking headers. This calls `/api/routes?sort=...&order=...`; the server does the sorting.
- `low_sample` rows are greyed with "not enough data".
- Under 640 px: one card per route.
- Row click → `/routes/:id`.

### Route detail (`/routes/:routeId`)
- Header: name, `ScoreBadge`, sample size.
- `summary_text` as a bulleted plain-language list.
- `RouteMap`: MapLibre, OpenStreetMap standard raster tiles
  (`https://tile.openstreetmap.org/{z}/{x}/{y}.png`, maxzoom 19, attribution "© OpenStreetMap contributors"
  linked to https://www.openstreetmap.org/copyright). If tiles fail to load, the plain background stays; no error shown.
  Shape line, stop dots (click → stop ETA), vehicles as circles with a tooltip showing the ping age.
  Fit bounds to the shape.
- `HourlyHeatmap`: a 16-column (06–21) grid, rows weekday/weekend, cells coloured by index,
  grey when there's no data, tooltip with index, EWT and n.
- `HeadwayHistogram`: Recharts bar chart with a vertical reference line at the scheduled headway.
  Caption: "Bars left of the line = buses closer together than planned (bunching)."

### Stop ETA (`/stops`, `/stops/:stopId`)
- Search box → `/api/stops?q=` (debounced 250 ms) → result list.
- For the selected stop: a list of `EtaRow`s: route chip, "about 6 min", a `RangeBar`
  (a horizontal bar from p10 to p90 with a tick at the median, scaled to 0–30 min),
  `ConfidencePill`, "last ping 18 s ago".
- Empty state: "No buses expected in the next hour on routes we track."
- **Near me.** Two buttons above the search box: "Near me" (`navigator.geolocation`) and
  "Use demo location" (`/api/meta` `map_center`). Either one calls
  `/api/stops/nearby?lat=&lon=` and shows:
  - a small `NearbyMap` (MapLibre) with the search point and nearby stops; tapping a stop opens
    `/stops/:stopId` with its full arrivals; tapping anywhere else on the map searches again
    around that point;
  - a list sorted by distance ("240 m"), each row with the stop name and its next 2 arrivals
    as range chips (route, "about 6 min (4–9)", coloured by confidence).
  - If geolocation is denied, or the search finds no stops (the app retries at 3000 m before
    giving up), say: "No tracked stops near you. This demo covers a synthetic Delhi network."
    with a "Use demo location" button.

### Feed Health (`/health`)
- One `HealthCard` per check: label, big value, a status dot (ok/warn/bad with words), the
  plain sentence, the threshold text.
- A 24 h Recharts line chart per check (series from `/api/feed/health`).
- Totals strip: fetches, duplicate fetches, stale/invalid/repeated pings dropped.

### Methodology (`/methodology`)
- Static content written from `docs/METHODOLOGY.md` in plain words: each metric's definition,
  the reliability formula verbatim, the ghost definition, the ETA method and its limitation.
- Live back-test block from `/api/backtest`: `verdict_text`, a per-horizon table, and a coverage
  bar against the 80% target. If coverage < 70%, show the "too narrow" warning.

## Components

`ScoreBadge`, `ConfidencePill`, `RangeBar`, `HealthCard`, `RouteMap`, `NearbyMap`, `HourlyHeatmap`,
`HeadwayHistogram`, `Updated`, `DataModeBanner`, `Layout`, `Loading`, `ErrorBox`, `EmptyState`.

## Copy rules (also used by the API's `summary_text`)

| Condition | Sentence |
|---|---|
| bunching_share ≥ 0.15 | "Buses on this route often arrive in bunches: {p}% of gaps are under half the timetable spacing." |
| ewt_s ≥ 60 | "Riders wait about {m} min longer than the timetable spacing implies." |
| ewt_s < 60 | "Waits are close to what the timetable spacing implies." |
| ghost_rate ≥ 0.05 | "In {p}% of 15-minute windows no bus was visible at all." |
| ping_gap_p90_s ≥ 90 | "Bus positions often go silent for over a minute, so live times here are less certain." |
| low_sample | "Based on only {n} gaps between buses. Treat this score with caution." |

Words, not jargon: "gaps between buses", not "headways"; "extra wait", not "EWT"
(EWT may appear in tooltips with an explanation).

## States

Every data view handles loading (skeleton), error (`ErrorBox` with retry), and empty.
`api.ts` throws a typed `ApiError`. No silent failures.

## Mocks

`src/mocks/*.json` copied from the API.md examples. `VITE_USE_MOCKS=1 npm run dev` lets
frontend work start before the backend exists.

## My commute card (top of Stop ETA, step 9)
- `rider_id` = `crypto.randomUUID()` in localStorage (`bustruth_rider_id`). Calls `/api/me/*` (API.md).
- Empty state: text box "Describe your commute, e.g. 867 from Civil Lines around 8:10 on weekdays" + Save.
- Saved state: route chip + reliability badge (with sample size), the stop, the next arrivals as range chips,
  the hint if route/stop wasn't found, then small grey "<source line> · Remembered by Geniffy".
- "What does Geniffy remember?" panel (`/api/me/ask`, default question "What do you remember about me?") and a
  "Forget me" button behind a confirm dialog (`DELETE /api/me`, then clear localStorage).
- Route detail shows "★ Your commute route" when it is the saved route (route id kept in localStorage).
- If `/api/me/*` returns 503, show only a quiet grey note; the rest of the page is unaffected.
