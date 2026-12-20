<p align="center">
  <img src="https://www.buildathon.studio1hq.com/brand-kit/readme-banner.jpg" alt="Buildathon 2026 by Studio1" width="100%" />
</p>

<h1 align="center">BusTruth</h1>

<p align="center">Tracking apps tell you when the bus will come. BusTruth tells bus riders how much to believe it, and remembers their commute.</p>

<p align="center">
  <img src="https://img.shields.io/badge/Buildathon-2026-2f8cff?style=flat-square" alt="Buildathon 2026" />
  <img src="https://img.shields.io/badge/Problem%20statement-PS--06-f26a1b?style=flat-square" alt="Problem statement PS-06" />
  <img src="https://img.shields.io/badge/Memory-Geniffy-17b26a?style=flat-square" alt="Built with Geniffy" />
</p>

<p align="center">
  <a href="#demo">Demo</a> ·
  <a href="#the-problem">Problem</a> ·
  <a href="#how-geniffy-is-used">Geniffy</a> ·
  <a href="#run-it-locally">Run it</a> ·
  <a href="#team">Team</a>
</p>

---

## Demo

| | |
| --- | --- |
| Video (1 minute) | [Watch on Google Drive](https://drive.google.com/file/d/155Y_Lql-ieCzxuY4DC48oJyVAlIQ8J5r/view) |
| Live app | [bustruth.onrender.com](https://bustruth.onrender.com) |
| Slides (PDF) | [docs/slides.pdf](docs/slides.pdf) |
| Problem statement | PS-06 · Open Innovation ([all statements](https://www.buildathon.studio1hq.com/problem-statements)) |

> The live app runs on Render's free tier: if nobody has opened it for a while, the first load takes about a minute to wake up.

Sign up with any email to open the app; everything past the Welcome page needs an account.

| Try this | Where |
|---|---|
| Route reliability scores | [Routes](https://bustruth.onrender.com/) |
| Arrival ranges + "My commute" (Geniffy) | [Map & ETA](https://bustruth.onrender.com/stops) |
| Ask Geniffy what it remembers | [Assistant](https://bustruth.onrender.com/assistant) |
| Feed audit | [Feed health](https://bustruth.onrender.com/health) |
| Back-test accuracy | [Methodology](https://bustruth.onrender.com/methodology) |

## The problem

Bus riders rely on real-time tracking apps, but those apps show a single arrival time taken straight from a
city's public feed (GTFS-RT), with no sign of how often that feed is wrong, late or missing buses. Riders
can't tell a trustworthy prediction from a guess, and they have to look up the same route and stop every day.

## What we built

BusTruth reads a city's public real-time bus feed, checks how trustworthy it is, and shows riders:

- a **reliability score** for every route;
- **arrival times as a range** ("about 6 min, range 4–9"), back-tested, with their measured accuracy public
  (arrives within this range about 74% of the time in our back-test: measured coverage 73.7% against an 80% target,
  below target; n = 9,667 arrivals on hold-out 2026-12-18);
- **My commute**: describe your commute once, and BusTruth opens on your route and the next buses at your stop,
  in every later session. You can also ask about it, or press "Forget me".

It also publishes a Feed Health page for the feed itself.

> **Data:** by default BusTruth runs on a **synthetic Delhi-style network** with injected feed faults, so it
> works without a Delhi OTD API key. Every page says so. See [Switching to live OTD data](#switching-to-live-otd-data).

## How Geniffy is used

Geniffy is BusTruth's memory layer. A rider describes their commute once, such as "867 from Civil Lines around
8:10 on weekdays", and from then on BusTruth opens on that route's reliability score and the next buses at that
stop, as ranges. Close the app, come back later, and it still knows the commute.

| Step | What happens | Code |
| --- | --- | --- |
| Save | What the rider types (300 characters max) is saved to their own space with `memories.add`. | [`api/me.py`](api/me.py) (`save_commute`) |
| Return | The rider opens the Map & ETA page or the Assistant in a later session; the browser sends the same anonymous rider id. | [`web/src/components/MyCommute.tsx`](web/src/components/MyCommute.tsx), [`web/src/api.ts`](web/src/api.ts) |
| Retrieve | Before the commute card is drawn, BusTruth runs `search()` and `context()` on the rider's space; the Assistant uses `ask()`. | [`api/me.py`](api/me.py) (`get_commute`, `ask`), [`web/src/pages/Assistant.tsx`](web/src/pages/Assistant.tsx) |
| Continue | The memory is matched to a route and stop, and BusTruth shows that route's reliability score and the next arrivals at that stop. | [`api/me.py`](api/me.py) (`match_commute`, `get_commute`) |

- **Spaces:** one per rider, `bustruth-rider-<uuid>`, from a random id the browser keeps in localStorage. Riders never share a space. See [`api/geniffy_client.py`](api/geniffy_client.py) (`space_id`).
- **Privacy:** only the commute text the rider types is stored (no name, email or location), inside one Geniffy space per anonymous `rider_id`. Pressing **Forget me** in the My commute card or Assistant deletes that rider's entire Geniffy space via `forget_space` ([`api/me.py`](api/me.py) `forget`, [`web/src/api.ts`](web/src/api.ts) `forgetMe`) and clears the browser's `rider_id`. Note that the Geniffy service provider may keep server or access logs that we do not control.
- **Key:** `GENIFFY_API_KEY` lives in `.env` on the server only (see [`.env.example`](.env.example)) and is never committed.

### Built with Geniffy

BusTruth was built with Claude Code connected to Geniffy over MCP.

![Claude Code connected to Geniffy over MCP](docs/geniffy-mcp.png)

### Pre-existing work

None. The first commit in this repository is dated 18 Dec 2026, during the online build round (12 to 19 Dec 2026),
and all code here was written after it.

## Impact

Riders see how far to trust an arrival time before they plan around it, instead of a single number that may be
wrong. They describe their commute once and BusTruth opens on it every time, so there's no re-searching the same
route and stop each day. Cities and feed operators get a public Feed Health page showing where their feed fails.

## How it works

![Architecture](docs/architecture.png)

The worker reads the bus feed (simulated by default, or Delhi OTD), cleans it and writes reliability metrics and
arrival ranges to PostgreSQL + PostGIS. FastAPI serves them to the React app, and its `/api/me/*` routes save,
recall and forget each rider's commute in that rider's own Geniffy space.

`sim` (or Delhi OTD) → `worker` (poll, dedupe, clean → snap to shape → stop passages →
metrics → segment times → back-test) → PostgreSQL + PostGIS → FastAPI → React + MapLibre + Recharts.
The FastAPI `/api/me/*` routes talk to Geniffy for each rider's commute memory.

Every metric and the exact reliability formula: [docs/METHODOLOGY.md](docs/METHODOLOGY.md).
Architecture: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Project structure

```
.
├── README.md            # this file
├── .env.example         # every key the app needs, no values
├── .gitignore           # includes .env
├── docs/
│   ├── slides.pdf       # the Buildathon presentation
│   ├── geniffy-mcp.png  # Claude Code connected to Geniffy over MCP
│   └── *.md             # PRD, architecture, methodology, API, decisions
├── api/                 # FastAPI app; me.py + geniffy_client.py are the only code that talks to Geniffy
├── worker/              # feed poller, simulator, metrics, ETA model, back-test
├── web/                 # React + Vite frontend
├── db/                  # PostgreSQL + PostGIS schema
└── tests/               # pytest suites for api and worker
```

## Run it locally

Needs Docker with Compose v2.

```bash
git clone https://github.com/BlaZe08-Dev/Where-is-my-bus.git
cd Where-is-my-bus
cp .env.example .env             # add GENIFFY_API_KEY
docker compose up --build        # or: make up
```

| What | Where |
|---|---|
| Web app | http://localhost:5173 |
| API docs | http://localhost:8000/docs |
| Simulator feed | http://localhost:8090/api/realtime/VehiclePositions.pb?key=x |

On the first start the worker backfills 7 days of simulated history and processes it
(a few minutes), then polls the live simulator every 30 s.

Never commit `.env`. Keep `GENIFFY_API_KEY` in server code only.

### Switching to live OTD data

1. Register for a key at otd.delhi.gov.in.
2. In `.env`: `DATA_MODE=live`, `OTD_KEY=<your key>`, and `OTD_STATIC_GTFS_URL` or `OTD_STATIC_GTFS_PATH`.
3. `make reset-live`. This wipes the simulated database first, because sim and live data never mix.

The UI switches its banner from "Simulated data" to "Live data from Delhi OTD".
If `DATA_MODE=live` but `OTD_KEY` is empty, or the database still holds simulated rows, the worker
prints why and refuses to start. It never falls back to simulated data. To go back to simulation, set
`DATA_MODE=simulated` and run `make reset && make up`.
Read the OTD terms and conditions before publishing anything. BusTruth never republishes the raw feed.

### Deploy to Render

One free web service plus one free Render Postgres, defined in `render.yaml`. The image
(`Dockerfile.render`) runs the API, the built web app and the worker loop in a single process
(`python -m worker.cloud`), using the in-process simulator as the feed. Local `docker compose` is unchanged.

1. Push this repo to GitHub.
2. Render dashboard → **New +** → **Blueprint** → connect the repo → **Apply**.
3. When prompted, paste your `GENIFFY_API_KEY`. My commute needs it.
4. Wait for the first deploy (about 5 min build, then about 2 min of backfill and processing). Open the `bustruth` service URL.

> **The free instance sleeps after 15 min idle.** The first load after a sleep takes about 1 minute,
> and the feed only collects data while the instance is awake. Free Render Postgres databases expire after a limited time.

### Development

This repo is set up for Claude Code: `CLAUDE.md` (plus `worker/`, `api/`, `web/` CLAUDE.md files),
specs in `docs/`, the step-by-step plan in `docs/BUILD_PLAN.md`, progress in `PROGRESS.md`.
Slash commands: `/step <n>`, `/gate`, `/review`, `/status`.

```bash
make gate     # ruff + pytest + web typecheck/build
make test     # pytest in the worker container (uses the bustruth_test database)
make logs s=worker
make psql c="select count(*) from raw_pings"
```

A second clone shares this one's data, because the compose project is named `bustruth`. Start a second copy
under another name, and stop the first one, since the ports are fixed: `docker compose -p <other-name> up --build`.

## Tech stack

| Layer | Choice |
| --- | --- |
| Frontend | React 19, Vite, MapLibre, Recharts, Clerk (sign-in page) |
| Backend | Python, FastAPI, PostgreSQL + PostGIS, worker loop for the GTFS-RT feed |
| AI model | No model of our own; rider questions are answered by Geniffy's `ask()` |
| Memory | Geniffy |

## Team

| Name | Role | GitHub |
| --- | --- | --- |
| Neelesh Malakar | Backend & data | [@BlaZe08-Dev](https://github.com/BlaZe08-Dev) |
| Suraj Kumar Pradhan | Frontend | [@suraj17-ui06](https://github.com/suraj17-ui06) |

## Submission checklist

- [ ] The demo shows save, return, retrieve and continue
- [x] Geniffy is used in the core flow, with links to the files above
- [x] The 3-minute video and the slides (PDF) are linked
- [x] `.env.example` is included and no keys are committed
- [ ] The developer feedback form is submitted

---

<p align="center">Built at <a href="https://www.buildathon.studio1hq.com">Buildathon 2026</a> by Studio1 · Memory by <a href="https://geniffy.com">Geniffy</a></p>
