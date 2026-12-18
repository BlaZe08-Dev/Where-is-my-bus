---
description: Show build status — steps done, services up, key row counts
---

1. Summarise `PROGRESS.md`: steps done, the next step, and open acceptance criteria.
2. `make ps`: which services are up.
3. If the db is up, run via `make psql` (non-interactive `-c`):
   `SELECT (SELECT count(*) FROM feed_fetches) fetches, (SELECT count(*) FROM raw_pings) pings,
   (SELECT count(*) FROM stop_passages) passages, (SELECT count(*) FROM route_summary WHERE reliability_index IS NOT NULL) routes_scored,
   (SELECT coverage FROM backtest_summary WHERE horizon_min=0) coverage;`
4. Answer in a compact table. No changes.
