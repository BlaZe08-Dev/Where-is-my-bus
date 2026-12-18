SHELL := /bin/bash
DC := docker compose
s ?= worker

.PHONY: up down ps logs psql process backtest backfill test test-fast lint web-check gate reset reset-live dump

up:            ## build and start all services
	$(DC) up --build -d
	@echo "web http://localhost:5173  ·  api http://localhost:8000/docs  ·  sim http://localhost:8090/health"

down:
	$(DC) down

ps:
	$(DC) ps

logs:          ## make logs s=worker
	$(DC) logs -f --tail=200 $(s)

psql:          ## make psql  (or: make psql c="select count(*) from raw_pings")
	@if [ -n "$(c)" ]; then $(DC) exec -T db psql -U $${POSTGRES_USER:-bustruth} -d $${POSTGRES_DB:-bustruth} -c "$(c)"; \
	else $(DC) exec db psql -U $${POSTGRES_USER:-bustruth} -d $${POSTGRES_DB:-bustruth}; fi

process:
	$(DC) exec worker python -m worker.processor

backtest:
	$(DC) exec worker python -m worker.backtest

backfill:
	$(DC) exec worker python -m worker.simulate backfill

dump:          ## print the current sim snapshot
	curl -s "http://localhost:8090/api/realtime/VehiclePositions.pb?key=x" | $(DC) exec -T worker python -m worker.tools.dump_pb

test:
	$(DC) run --rm worker pytest -q

test-fast:
	$(DC) run --rm worker pytest -q -m "not slow"

lint:
	$(DC) run --rm --no-deps worker ruff check .

web-check:
	cd web && npm run typecheck && npm run build

gate:          ## must PASS before a step is done
	@set -o pipefail; fail=0; \
	echo "== ruff";   $(MAKE) -s lint      || fail=1; \
	echo "== pytest"; $(MAKE) -s test      || fail=1; \
	echo "== web";    $(MAKE) -s web-check || fail=1; \
	if [ $$fail -eq 0 ]; then echo "GATE: PASS"; else echo "GATE: FAIL"; exit 1; fi

reset:         ## wipes the database volume
	$(DC) down -v

reset-live:    ## wipe, then start in live OTD mode (needs OTD_KEY and DATA_MODE=live in .env)
	$(DC) down -v
	@grep -q '^DATA_MODE=live' .env || (echo "set DATA_MODE=live in .env first" && exit 1)
	@grep -q '^OTD_KEY=.\+' .env || (echo "set OTD_KEY in .env first" && exit 1)
	$(DC) up --build -d
