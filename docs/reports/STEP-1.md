# Step 1: compose, schema, scaffold

## Built
- **Web scaffold** (`web/`): Vite 8 + React 19 + TypeScript, hand-written instead of the create-vite template (no demo files).
  `package.json` scripts `dev`, `build`, `typecheck` (`tsc --noEmit`), `preview`. Deps: react-router-dom, recharts, maplibre-gl.
  `vite.config.ts` proxies `/api` → `process.env.VITE_API_TARGET ?? "http://localhost:8000"`.
  `src/api.ts` (`getMeta()`, typed `ApiError`), `components/Layout.tsx` (top bar, nav, footer, API error box),
  `components/SimBanner.tsx` (yellow strip when `data_mode === "simulated"`), five placeholder pages
  (Scorecards, RouteDetail, StopEta, FeedHealth, Methodology: "Coming in step 7"), routes per FRONTEND.md.
  The existing `src/types.ts` is unchanged.
- **sim placeholder**: `simulate.serve()` answers `GET /health` → `{"ok": true}` (stdlib `http.server`, no new dependency); other paths 404.
- **Tests**: `tests/worker/test_db.py`. It runs `init_schema` twice and checks that every table in `ALL_TABLES` (= DATA_MODEL.md) exists.
  `tests/worker/test_timeutil.py` was already in the scaffold and covers the IST midnight edges.
- Scaffold verified (compose, Makefile, Dockerfiles, schema, config, db, run, api main/meta): used as-is.

## Deviations from docs (and why)
- **Nav has 4 links + the "BusTruth" logo link = 5 links.** There are 5 pages, but Route detail needs a `:routeId`,
  so it is reached from a scorecard row, not the nav.
- **File permissions:** `db/schema.sql` is now 644 and `db/002_test_db.sh` 755. On this checkout they were 600, so the
  postgres container (uid 999) could not read the init scripts (`psql: ... 001_schema.sql: Permission denied`) and `db` exited.
  Git already records 644/755; the 600s came from this checkout's umask, so nothing changes in git. If a fresh clone hits this, run `chmod a+r db/*` then `make reset && make up`.

## Known gaps
- Pages are placeholders (step 7). No `src/mocks/` yet (FRONTEND.md mocks are optional until step 7).
- The sim serves `/health` only; the feed and the static zip come in step 2.
- Web container only hot-reloads `src/` (compose mounts `./web/src`); config changes need `make up` (rebuild).

## Gate output
```
== ruff
All checks passed!
== pytest
....................                                                     [100%]
20 passed in 0.45s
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
make ps: api, db (healthy), sim, web, worker: all Up
curl :8090/health            -> {"ok": true}
curl :8000/api/health        -> {"ok":true}
curl :8000/api/meta          -> {"data_mode":"simulated","feed_source":"sim","city_name":"Delhi (synthetic network)",
                                 "now":"2026-12-19T00:32:03+05:30","first_service_date":null,"holdout_date":null,
                                 "n_routes":0,"built_at":null}
curl :5173/api/meta (proxy)  -> same JSON
curl :8000/docs              -> 200
curl :5173/                  -> index.html (<title>BusTruth), /src/main.tsx 200
worker log                   -> INFO worker ready (data_mode=simulated)
public tables in bustruth    -> 28 (25 app tables + PostGIS's spatial_ref_sys/geography_columns/geometry_columns)
```
