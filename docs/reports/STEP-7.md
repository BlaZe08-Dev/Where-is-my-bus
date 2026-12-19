# Step 7: Frontend

## Built

- `web/src/api.ts`: one getter per API.md endpoint plus `useApi(fn, deps, refreshMs?)`: loading, typed `ApiError`
  (uses the API's `detail`, so a 404 reads "route not found"), retry, and a quiet 30 s refetch that keeps the old data.
- `web/src/format.ts`: label colours (#1a7f37 / #b26a00 / #c62828), %, min, IST "HH:MM:SS", the range text.
- Components: `ScoreBadge` (number + word + colour, grey "not enough data" for `low_sample`), `ConfidencePill`,
  `RangeBar` (p10–p90 bar, median tick, 0–30 min scale), `HealthCard` (value, status dot + word, plain sentence,
  threshold, 24 h Recharts line), `HourlyHeatmap` (16 × 2 grid, grey = no data, title/aria tooltip with index, EWT, n),
  `HeadwayHistogram` (numeric axis, red reference line at the scheduled headway, FRONTEND caption), `RouteMap`
  and `NearbyMap` (MapLibre, CARTO raster, attribution), `Updated`, and `Loading` / `ErrorBox` / `EmptyState` in
  `States.tsx`. `Layout` passes `meta` to the pages through the Outlet context (Stop ETA's demo location).
- Pages: **Scorecards** (server-side sort by header click, cards with a sort dropdown under 640 px, row/card →
  detail), **Route detail** (header + sample, `summary_text`, live map refreshing every 30 s, heatmap, histogram),
  **Stop ETA** (250 ms debounced search, Near me / Use demo location, retry at 3000 m, nearby map: tap a stop to open it,
  tap elsewhere to search again, list with 2 range chips coloured by confidence, the no-stops message, arrivals with a
  30 s refresh), **Feed health** (totals strip + 6 cards), **Methodology** (plain-language METHODOLOGY, formula
  verbatim, live back-test: verdict, coverage bar vs the 80% target, per-horizon table, "too narrow" warning < 70%).
- `vite.config.ts` + `mapStyle.ts`: MapLibre v6 finds its web worker relative to its own module, which Vite's
  pre-bundling and the production build both break ("Worker failed to load", the map never fires `load`, no route
  line). Fixed with `setWorkerUrl(maplibre-gl-worker.mjs?url)` and `optimizeDeps.exclude`. Checked in the dev
  container and in `vite preview` of the build.
- Both maps catch a missing WebGL2: they show "The map needs WebGL…" and the rest of the page still renders.
  Before this, a device without WebGL2 got a blank page.

## Deviations from docs (and why)

- **No `src/mocks/*.json` / `VITE_USE_MOCKS`.** The API already exists (step 6), so the mocks would be dead code.
- **Route detail "Updated" is the time the browser fetched it** (shown in IST). `/api/routes/{id}` has no `generated_at`.
- The **Scorecards sample** reads "18,109 gaps · 8 days" (FRONTEND copy rule: "gaps", not "headways").
- Only Route, Reliability, Extra wait and Ghost windows headers sort: the API's `sort` accepts only those keys.
- Stop search results list route ids (`R06`), because that's all `/api/stops` returns.

## Known gaps

- **CARTO basemap returns an "API KEY REQUIRED" placeholder tile** for `basemaps.cartocdn.com/light_all/…` (also the
  `a.` subdomain and the `rastertiles/` path, with or without a Referer; checked with curl on 2026-12-19). The
  route line, stops, buses and attribution draw on top of it. FRONTEND.md / web/CLAUDE.md mandate CARTO with no API
  key, so I didn't switch providers. **Needs a decision** (e.g. an OSM-tiles fallback, or a CARTO key).
  *Resolved after step 7 ("web: OSM base map"): switched to OpenStreetMap standard tiles; docs updated.*
- Single JS chunk 1.8 MB (MapLibre + Recharts). Vite warns; no code-splitting done.
- Visual checks used headless Chromium (SwiftShader WebGL) driven over DevTools. Geolocation is denied there, so
  "Near me" was tested on the denied path only. Tooltips (hover) weren't exercised.

## Manual checklist (375 px and 1280 px, headless Chromium, 2026-12-19)

| Check | Result |
|---|---|
| Every page at 375 and 1280 px, no horizontal overflow | `scrollWidth` = viewport on all 5 pages at 375 |
| Scorecards: table ≥ 640, cards < 640, sample size per route, sort | ✔ |
| Route detail: badge + "from 18,109 gaps … 8 days", summary list, map (shape fit, 24 stops, 9 buses), heatmap, histogram + timetable line | ✔ (basemap: see Known gaps) |
| Updated time + ping age on live views | Route: "9 buses … newest ping 22 s ago · Updated 11:54:38"; Stop: "Updated 11:55:06", "last ping 40 s ago" per row |
| Stop ETA: search "uttam" → 10 results | ✔ |
| Use demo location → 800 m empty → 3000 m retry → 12 stops, map + chips ("176 about 2 min (1–3)", "179 arriving now") | ✔ |
| Tap the nearby map off a stop → re-search | nearest stop changed to "Malviya Nagar Metro Gate 2 209 m" |
| Near me with geolocation denied → "No tracked stops near you…" + Use demo location | ✔ |
| Arrivals: RangeBar, ConfidencePill, ping age; empty state copy | ✔ (empty copy per FRONTEND, not hit live) |
| Feed health: 6 cards with status words, 24 h charts, totals strip | ✔ (acceptance 8) |
| Methodology: verdict, coverage 74% vs 80% bar, horizons table, formula verbatim | ✔ (acceptance 7) |
| Error state: `/routes/NOPE` → "Something went wrong: route not found" + Try again | ✔ |
| Loading skeleton | seen in an early capture |
| No-WebGL browser → map fallback text, rest of page renders | ✔ |
| Simulated banner on every page | ✔ |

Demo script (PRD §7): Poor/Fair route stop range → Feed health charts → sort scorecards, open the worst route
(867, 62.3 Fair) → bunching histogram + heatmap red hours → Good-route stop → Methodology coverage. All clickable.
Note: no route scores **Poor** in today's data (worst is 62.3 Fair), so step 1 of the demo shows a Fair route.

## Gate output

```
== ruff
All checks passed!
== pytest
66 passed, 1 warning in 81.35s (0:01:21)
== web
✓ built in 660ms
GATE: PASS
```
`make up` → all 5 services up; `/`, `/routes/R06`, `/stops`, `/health`, `/methodology`, `/api/meta` via :5173 → 200.

## Real numbers

| Metric | Value |
|---|---|
| Routes on scorecards | 12 (worst 867 at 62.3 Fair, best 179 at 96.6 Good) |
| Feed health, last 24 h | 1,574 fetches, 67 duplicate (4.3%), freshness 17 s, ping gap p90 40 s, missing trip 4.6% |
| Methodology back-test | pooled coverage 74%, MAE 55 s vs baseline 114 s, n 9,651 |
| Web build | 1,817.6 kB JS (515.5 kB gzip) + 524.6 kB worker |
