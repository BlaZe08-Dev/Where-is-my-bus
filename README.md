# BusTruth

**Tracking apps tell you when the bus will come. BusTruth tells you how much to believe it.**

### 🚍 Live demo: **[bustruth.onrender.com](https://bustruth.onrender.com)**

> Hosted on Render's free tier: if nobody has opened it for a while, the first load takes about a minute to wake up.

| Try this | Where |
|---|---|
| Route reliability scores | [Routes](https://bustruth.onrender.com/) |
| Arrival ranges + "My commute" (Geniffy) | [Map & ETA](https://bustruth.onrender.com/stops) |
| Ask Geniffy what it remembers | [Assistant](https://bustruth.onrender.com/assistant) |
| Feed audit | [Feed health](https://bustruth.onrender.com/health) |
| Back-test accuracy | [Methodology](https://bustruth.onrender.com/methodology) |

BusTruth reads a city's public real-time bus feed (GTFS-RT), checks how trustworthy it is,
and shows riders a reliability score per route and arrival times as a range ("about 6 min,
range 4–9"). It also publishes a Feed Health page for the feed itself. The ranges are
back-tested, and their measured accuracy is public.

> **Data:** by default BusTruth runs on a **synthetic Delhi-style network** with injected
> feed faults, so it works without a Delhi OTD API key. Every page says so. See
> "Switching to live OTD data" below.

## Quick start

Needs Docker with Compose v2.

```bash
cp .env.example .env
docker compose up --build        # or: make up
```

| What | Where |
|---|---|
| Web app | http://localhost:5173 |
| API docs | http://localhost:8000/docs |
| Simulator feed | http://localhost:8090/api/realtime/VehiclePositions.pb?key=x |

On the first start the worker backfills 7 days of simulated history and processes it
(a few minutes), then polls the live simulator every 30 s.

## How it works

`sim` (or Delhi OTD) → `worker` (poll, dedupe, clean → snap to shape → stop passages →
metrics → segment times → back-test) → PostgreSQL + PostGIS → FastAPI → React + MapLibre + Recharts.

Every metric and the exact reliability formula: [docs/METHODOLOGY.md](docs/METHODOLOGY.md).
Architecture: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Switching to live OTD data

1. Register for a key at otd.delhi.gov.in.
2. In `.env`: `DATA_MODE=live`, `OTD_KEY=<your key>`, and `OTD_STATIC_GTFS_URL` or `OTD_STATIC_GTFS_PATH`.
3. `make reset-live`. This wipes the simulated database first, because sim and live data never mix.

The UI switches its banner from "Simulated data" to "Live data from Delhi OTD".
If `DATA_MODE=live` but `OTD_KEY` is empty, or the database still holds simulated rows, the worker
prints why and refuses to start. It never falls back to simulated data. To go back to simulation, set
`DATA_MODE=simulated` and run `make reset && make up`.
Read the OTD terms and conditions before publishing anything. BusTruth never republishes the raw feed.

## How BusTruth uses Geniffy

Geniffy is BusTruth's memory layer. It is how BusTruth remembers each rider's commute and answers for them:
a rider describes their commute once, such as "867 from Civil Lines around 8:10 on weekdays", and from then on
BusTruth opens on their route's reliability score and the next buses at their stop, as ranges. Close the app,
come back later, and it still knows your commute.

| Step | What happens | Code |
|---|---|---|
| One space per rider | Each rider gets their own Geniffy space, `bustruth-rider-<uuid>`, from a random id the browser keeps in localStorage. Riders never share a space. | [`api/geniffy_client.py`](api/geniffy_client.py) (`space_id`) |
| Save | What the rider types (300 characters max) is saved with `memories.add`. | [`api/me.py`](api/me.py) (`save_commute`) |
| Recall before showing | Before the commute card is drawn, BusTruth runs `search` and `context` on the rider's space, matches the memory to a route and stop, and shows that route's score and next arrivals. | [`api/me.py`](api/me.py) (`get_commute`) |
| Ask | The Assistant page asks Geniffy questions about the saved commute with `ask`. | [`api/me.py`](api/me.py) (`ask`), [`web/src/pages/Assistant.tsx`](web/src/pages/Assistant.tsx) |
| Forget me | The "Forget me" button deletes the rider's whole space with `forget_space` and clears the id from the browser. | [`api/me.py`](api/me.py) (`forget`), [`web/src/api.ts`](web/src/api.ts) (`forgetMe`) |

The web side lives in [`web/src/components/MyCommute.tsx`](web/src/components/MyCommute.tsx) and
[`web/src/pages/Assistant.tsx`](web/src/pages/Assistant.tsx); the calls go through [`web/src/api.ts`](web/src/api.ts).

- **What is stored:** only the text the rider types, under the anonymous id. No name, email or location.
- **Key:** put `GENIFFY_API_KEY=<your key>` in `.env` (see [`.env.example`](.env.example)), then
  `docker compose up -d --build api`. The key stays on the server and is never committed.

## Built with Geniffy

BusTruth was built with Claude Code connected to Geniffy over MCP.

<!-- Screenshot of Claude Code connected to Geniffy over MCP goes here: save it as docs/geniffy-mcp.png -->
![Claude Code connected to Geniffy over MCP](docs/geniffy-mcp.png)

## Pre-existing work

None. The first commit in this repository is dated 18 Dec 2026, during the online build round (12 to 19 Dec 2026),
and all code here was written after it.

## Deploy to Render

One free web service plus one free Render Postgres, defined in `render.yaml`. The image
(`Dockerfile.render`) runs the API, the built web app and the worker loop in a single process
(`python -m worker.cloud`), using the in-process simulator as the feed. Local `docker compose` is unchanged.

1. Push this repo to GitHub.
2. Render dashboard → **New +** → **Blueprint** → connect the repo → **Apply**.
3. When prompted, paste your `GENIFFY_API_KEY`. My commute needs it.
4. Wait for the first deploy (about 5 min build, then about 2 min of backfill and processing). Open the `bustruth` service URL.

> **The free instance sleeps after 15 min idle.** The first load after a sleep takes about 1 minute,
> and the feed only collects data while the instance is awake. Free Render Postgres databases expire after a limited time.

## Development

This repo is set up for Claude Code: `CLAUDE.md` (plus `worker/`, `api/`, `web/` CLAUDE.md files),
specs in `docs/`, the step-by-step plan in `docs/BUILD_PLAN.md`, progress in `PROGRESS.md`.
Slash commands: `/step <n>`, `/gate`, `/review`, `/status`.

```bash
make gate     # ruff + pytest + web typecheck/build
make test     # pytest in the worker container (uses the bustruth_test database)
make logs s=worker
make psql c="select count(*) from raw_pings"
```

## Troubleshooting

- **A second clone shares this one's data.** The compose project is named `bustruth` (top of
  `docker-compose.yml`), so every clone uses the same containers and volumes, including the database.
  Start a second copy under another name, and stop the first one, since the ports are fixed:
  `docker compose -p <other-name> up --build`.

## Not in scope

ML models, ticketing/payments, trip planning, rider accounts, multi-city, a native mobile app.
