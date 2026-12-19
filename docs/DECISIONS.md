# Decision log

Short ADRs. Don't reverse one without the user's OK. Add a new entry that supersedes it instead.

### D1: Simulated data is the default; OTD behind a key
The OTD key needs an approval of unknown length, and the feed's status in Dec 2026 is
unconfirmed. **Decision:** a seeded simulator serves GTFS-RT `.pb` over HTTP and backfills
history. The real OTD poller switches on with `OTD_KEY` + `DATA_MODE=live` (step 8).
**Consequence:** `meta.data_mode` drives a banner on every page; the pitch says which data is real.

### D2: PostgreSQL 16 + PostGIS (as the brief recommends)
The user asked for the brief's stack. ~1M pings is easy for plain Postgres with the brief's
indexes. TimescaleDB is not used.

### D3: Hot spatial maths in Python; PostGIS for storage and output
Snapping ~1M pings with `ST_LineLocatePoint` per row is slower to iterate on than numpy +
shapely over one trip at a time. An equirectangular projection around the city centre is
accurate to < 0.5% across 40 km, well below GPS noise. PostGIS holds the `geom` columns,
produces GeoJSON for the map, and is there for ad-hoc queries. No pyproj.

### D4: TIMESTAMPTZ in the database, int64 seconds in numpy
The brief's schema uses TIMESTAMPTZ. Numeric work (gaps, interpolation, resampling) is
simpler in integer seconds. Convert at the SQL boundary; `timeutil.py` is the only IST-aware module.

### D5: Reliability is judged on observed headways, not the timetable
OTD documents `stop_times.txt` as a constant-speed estimate. Scoring "lateness" against it
would measure the timetable's error, not the buses'.

### D6: ETA by resampling historical segment times, with fallbacks
The brief rules out ML. Resampling gives a distribution directly; percentiles give the range.
Fallback order: segment-hour → route pace for that hour → route all-day pace.

### D7: Independent segment draws in v1 (superseded by D13)
Simple and fast, but known to under-cover, because real delays are correlated along a trip
(the simulator deliberately has a trip-level factor). The back-test exposes it; the fix
(one shared quantile per resample) is a stretch task.

### D8: Five compose services from three images
`db` (postgis image), `sim` + `worker` (worker image, different commands), `api`, `web`
(Vite dev server proxying `/api`). `docker compose up --build` starts everything.

### D9: Vite + React + TypeScript, no UI kit
TypeScript catches API-contract drift (`types.ts` mirrors API.md). No UI kit keeps the bundle
small and avoids fighting library styles overnight.

### D10: The simulator runs on the wall clock, with backfilled history
Live views need "now". The sim server generates today's service on the wall clock, so the
map moves for real. History for EWT, segment times and the back-test comes from an
in-process backfill of the previous 7 days through the same poller code. Service hours
default to 05:00–24:00 IST so late-night building still shows buses (set 00:00–24:00 to
demo at any hour).

### D11: One direction per route
OTD itself splits onward and return trips into separate routes. Treating each as its own
route keeps shape projection unambiguous.

### D12: The API imports the worker's ETA code
`/api/stops/{id}/eta` and `backtest.py` call the same `EtaModel.predict`, so the published
accuracy is the accuracy of what riders see.

### D13: Correlated segment draws with a Gaussian copula
Replaces D7. Each resample shares one trip factor across segments (METHODOLOGY §5 step 4), and
ρ is estimated from training data as the mean Spearman correlation of consecutive segment ranks.
On the 7-day sim (hold-out 2026-12-18): ρ = 0.165, pooled coverage 0.683 → 0.739, MAE 55.4 → 55.3 s
(STEP-5.md, "v2"). Still below the 80% target; no further tuning on the hold-out day.

### D14: Geniffy stores each rider's commute in plain words
"My commute" saves a rider's free-text commute in Geniffy (required by Studio1). The rider is an anonymous
browser-made UUID (space `bustruth-rider-<uuid>`): no accounts, no personal data. Route and stop are matched to the
network by plain string matching, no LLM. Geniffy is optional at runtime: no key → the feature is off (503) and
everything else works. "Forget me" deletes the whole space.
