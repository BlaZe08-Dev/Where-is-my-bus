# BusTruth — Claude Code project memory

BusTruth audits a city's public real-time bus feed (GTFS-RT). It scores each route's
reliability, shows arrival times as a **range** ("about 6 min, range 4–9"), back-tests
those ranges, and publishes a Feed Health page. Pitch: *Tracking apps tell you when the
bus will come. BusTruth tells you how much to believe it.*

Full scope from the developer brief (`docs/source/BusTruth_Developer_Brief.pdf`), built
in the **8 steps in `docs/BUILD_PLAN.md`**. Simulated data runs by default; the real
Delhi OTD feed switches on with `OTD_KEY` (step 8). Never build ML, payments, accounts,
trip planning or multi-city.

## Read before you write code

| When | Read |
|---|---|
| Session start | this file, then `PROGRESS.md` (what's done, what's next) |
| Before any step | its section in `docs/BUILD_PLAN.md`: files, tests, "done when" |
| DB work | `docs/DATA_MODEL.md` + `db/schema.sql` |
| Any metric, ETA, back-test | `docs/METHODOLOGY.md`. **The formulas there are the spec.** |
| Endpoints or frontend fetches | `docs/API.md`. **The JSON shapes there are the contract.** |
| Simulator | `docs/SIMULATOR.md` |
| Frontend | `docs/FRONTEND.md` + `web/CLAUDE.md` |
| Services, loops, module ownership | `docs/ARCHITECTURE.md` |
| "Why X and not Y?" | `docs/DECISIONS.md`. Don't reopen a decision without asking. |
| Tests | `docs/TESTING.md` |

If code and a doc disagree, **the doc wins**. Fix the code, or stop and ask before editing
the doc. A deliberate doc change goes in the step report.

## Stack (locked; see DECISIONS.md)

- **Python 3.11+**: numpy, pandas, shapely, `gtfs-realtime-bindings`/protobuf, psycopg 3
  (+ psycopg_pool), FastAPI, uvicorn, httpx, pytest, ruff.
- **PostgreSQL 16 + PostGIS 3** (`postgis/postgis:16-3.4`).
- **Frontend:** Vite + React + TypeScript, react-router-dom, Recharts, MapLibre GL.
- **Docker Compose** services: `db`, `sim`, `worker`, `api`, `web`.

## Commands

```bash
cp .env.example .env          # once
make up                       # docker compose up --build -d   → web http://localhost:5173, api http://localhost:8000/docs
make logs s=worker            # follow one service's logs
make ps                       # service status
make psql                     # psql into the db
make process                  # run processor.run_all once inside the worker container
make backtest                 # run the back-test once
make test                     # pytest inside the worker container against bustruth_test
make gate                     # ruff + pytest + web typecheck/build — must PASS before a step is done
make reset                    # docker compose down -v (wipes the DB volume)
```

## Repo map

```
docker-compose.yml  .env.example  Makefile  pyproject.toml
db/schema.sql                 single source of truth for tables
worker/  config db timeutil geo feed_source simulate static_loader poller
         processor metrics eta backtest run   (+ Dockerfile, CLAUDE.md)
api/     main queries schemas deps            (+ Dockerfile, CLAUDE.md)
web/     src/{pages,components,mocks} api.ts types.ts  (+ Dockerfile, CLAUDE.md)
tests/   worker/ api/ conftest.py
docs/    specs; docs/reports/STEP-<n>.md written by you; docs/source/ the original brief
```

## Hard rules

1. **Keep the app runnable after every step.** `make up` must start cleanly and the web
   app must load (later screens may show "coming in step N" placeholders).
2. **Commit after each step** with `step <n>: <summary>` (BUILD_PLAN gives each message).
   Don't commit `.env` or `data/`.
3. **Never score a bus "late" against `stop_times.txt`.** The static schedule is used only for
   scheduled headways, the service window, and "should a bus be running" (METHODOLOGY §0).
4. **Every score carries its sample size**, in the API and the UI.
5. **Simulated vs live is always labelled.** `meta.data_mode` and `feed_fetches.source` are
   set by the worker; `/api/meta` exposes them; the UI shows a banner on every page.
   Never mix sim and live rows in one database.
6. **Deterministic simulation.** All randomness goes through `numpy.random.default_rng` seeded
   from `config.settings.SIM_SEED` (per day: `[seed, yyyymmdd]`).
7. **Schema changes go only in `db/schema.sql`** + `DATA_MODEL.md`, never ad-hoc DDL in Python.
   `init_schema` is idempotent; there are no migrations tools (it's a hackathon).
8. **Vectorise hot paths** (snapping, passages, resampling). COPY for bulk inserts.
9. **One ETA implementation**: `worker/eta.py`, imported by the API and the back-test.
10. Plain-language UI copy (FRONTEND.md §Copy).
11. Don't add dependencies outside the stack without asking. Don't print or commit `OTD_KEY`.
12. Never claim a test or command passed without running it and showing the output.

## Workflow per step

1. Read the step in `docs/BUILD_PLAN.md`; restate the goal in 2–3 lines.
2. Implement only that step's files. Keep the stub signatures; if one must change, update
   all callers and the docs in the same step.
3. Add the tests listed for the step.
4. Run `make gate` and `make up`, then check the step's "done when" list. Paste the real output.
5. Write `docs/reports/STEP-<n>.md` (built, deviations, known gaps, gate output) and tick
   `PROGRESS.md`.
6. `git add -A && git commit -m "step <n>: ..."`.
7. Stop and wait for the user unless told "continue".

## Definition of done

All acceptance criteria in `docs/TESTING.md` §1 pass, and the 2-minute demo in `docs/PRD.md` §7
runs end to end twice.
