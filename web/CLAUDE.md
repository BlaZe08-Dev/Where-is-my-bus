# web/ — frontend rules

- Read `docs/FRONTEND.md` (screens, components, copy) and `docs/API.md` (data shapes).
- `src/types.ts` mirrors `docs/API.md` exactly. All fetches go through `src/api.ts`.
  No `fetch` calls inside components.
- Until the API exists, `api.ts` can serve the fixtures in `src/mocks/*.json` when
  `VITE_USE_MOCKS=1`. The fixtures are copied from the examples in API.md.
- Mobile-first: everything must work at 375 px wide. Tables collapse to cards under 640 px.
- Every score shows its sample size. Every live view shows "Updated HH:MM:SS" and the
  last-ping age.
- Show a yellow **Simulated data** banner whenever `/api/meta` says `data_mode: "simulated"` (green "Live data from Delhi OTD" for `live`): `DataModeBanner`.
- Colours for reliability: ≥80 green `#1a7f37`, 60–79 amber `#b26a00`, <60 red `#c62828`.
  Never use colour alone; also show the number and a word (Good/Fair/Poor).
- Map: MapLibre with OpenStreetMap standard raster tiles (`tile.openstreetmap.org`, maxzoom 19) and the linked
  "© OpenStreetMap contributors" attribution. No API keys. Failed tiles leave the plain background, no error.
- Plain TypeScript + CSS modules or one `styles.css`. No UI kit, no Tailwind.
- `npm run typecheck` must pass (it is part of `make gate`).
