# Bara — common tasks. Needs GNU make, uv and Docker.
# On Windows: run from Git Bash with make installed (e.g. `winget install ezwinports.make`),
# or run the commands under each target by hand.

# Export .env to every command (dbt reads credentials from the environment).
# Keep `$` out of .env values: make would expand them.
-include .env
export

DBT := cd transform && uv run dbt
DBT_FLAGS := --profiles-dir .

.PHONY: help setup up up-db dagster-dev down ps logs psql migrate ingest-firms ingest-bmkg load-boundaries load-raw dbt-deps dbt-parse dbt-build dbt-test dbt-freshness test test-unit lint fmt boundaries

help:  ## List targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-14s %s\n", $$1, $$2}'

setup:  ## Install deps, git hooks, create .env if missing
	uv sync
	uv run pre-commit install
	@test -f .env || (cp .env.example .env && echo "Created .env - fill in FIRMS_MAP_KEY")

up:  ## Start Postgres + PostGIS and Dagster (UI on http://localhost:3000)
	docker compose up -d --wait postgres
	docker compose exec -T postgres sh -c 'psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB" -q -f /docker-entrypoint-initdb.d/02-dagster-db.sql'
	docker compose up -d --build --wait

up-db:  ## Start only Postgres (enough for tests and dbt)
	docker compose up -d --wait postgres

dagster-dev:  ## Dagster UI from the local venv instead of docker (http://localhost:3000)
	uv run dagster dev -m bara.orchestration.definitions

down:  ## Stop containers (the data volume is kept)
	docker compose down

ps:
	docker compose ps

logs:
	docker compose logs -f

psql:  ## Open psql inside the container
	docker compose exec postgres sh -c 'psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"'

migrate:  ## Create/upgrade the ops tables (load_log, quarantine)
	uv run python -m bara.db.connection

DAYS ?= 1
ingest-firms:  ## FIRMS into bronze + load_log. DATE=YYYY-MM-DD (first day, default today) DAYS=1..5
	uv run python -m bara.ingest.firms --days $(DAYS) $(if $(DATE),--date $(DATE))

ingest-bmkg:  ## BMKG forecasts for every village in transform/seeds/seed_villages.csv
	uv run python -m bara.ingest.bmkg

load-boundaries:  ## Provinces + regencies into PostGIS (run `make boundaries` first; ~6 min once)
	uv run python -m bara.ingest.boundaries

load-raw:  ## Validate fetched bronze files against contracts; load raw.* or quarantine
	uv run python -m bara.ingest.raw_loader --source all

dbt-deps:  ## Install dbt packages
	$(DBT) deps $(DBT_FLAGS)

dbt-parse: dbt-deps  ## Build transform/target/manifest.json (Dagster loads it)
	$(DBT) parse $(DBT_FLAGS)

dbt-build:  ## dbt run + test. SELECT="+model" to narrow
	$(DBT) build $(DBT_FLAGS) $(if $(SELECT),--select $(SELECT))

dbt-test:  ## dbt tests only
	$(DBT) test $(DBT_FLAGS)

dbt-freshness:  ## Source freshness (FIRMS warn 6 h / error 24 h, BMKG warn 14 h / error 24 h)
	$(DBT) source freshness $(DBT_FLAGS)

test: dbt-parse  ## Unit + integration tests (needs `make up` or `make up-db`)
	uv run pytest

test-unit:  ## Unit tests only (no database)
	uv run pytest -m "not integration"

lint:  ## ruff + mypy --strict
	uv run ruff check src tests
	uv run ruff format --check src tests
	uv run mypy

fmt:  ## Auto-format
	uv run ruff check --fix src tests
	uv run ruff format src tests

boundaries:  ## Download geoBoundaries IDN ADM1 + ADM2 into data/reference (git-ignored)
	bash scripts/download_boundaries.sh
