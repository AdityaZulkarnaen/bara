# Bara — common tasks. Needs GNU make, uv and Docker.
# On Windows: run from Git Bash with make installed (e.g. `winget install ezwinports.make`),
# or run the commands under each target by hand.

.PHONY: help setup up down ps logs psql migrate ingest-firms ingest-bmkg load-boundaries test test-unit lint fmt boundaries

help:  ## List targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-14s %s\n", $$1, $$2}'

setup:  ## Install deps, git hooks, create .env if missing
	uv sync
	uv run pre-commit install
	@test -f .env || (cp .env.example .env && echo "Created .env - fill in FIRMS_MAP_KEY")

up:  ## Start Postgres + PostGIS and wait until healthy
	docker compose up -d --wait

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

test:  ## Unit + integration tests (needs `make up`)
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
