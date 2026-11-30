PY ?= python3.13
VENV ?= .venv
BIN := $(VENV)/bin
UV ?= uv

.PHONY: help install dev test lint seed collect analyze channels brief site run api web doctor docker-demo docker-full clean

help:
	@echo "install     Create .venv and install the project with dev extras"
	@echo "dev         Install and run the full demo pipeline into SQLite"
	@echo "test        Run the test suite"
	@echo "lint        Run ruff"
	@echo "seed        Load demo sources, channels, taxonomy and synthetic signals"
	@echo "collect     Fetch all enabled sources (network)"
	@echo "analyze     Run taxonomy tagging over unanalysed signals"
	@echo "channels    Recompute channel membership"
	@echo "brief       Build the daily brief"
	@echo "site        Regenerate the static site"
	@echo "run         collect + analyze + channels + brief + site"
	@echo "api         Serve the REST API on :8080"
	@echo "web         Serve the static site on :8000"
	@echo "doctor      Run environment self-checks"
	@echo "docker-demo docker compose --profile demo up -d"

install:
	$(UV) venv --python $(PY) $(VENV)
	$(UV) pip install -e ".[dev]"

dev: install
	$(BIN)/python -m app.cli demo

test:
	$(BIN)/python -m pytest

lint:
	$(BIN)/ruff check app tests

seed:
	$(BIN)/python -m app.cli seed

collect:
	$(BIN)/python -m app.cli collect

analyze:
	$(BIN)/python -m app.cli analyze

channels:
	$(BIN)/python -m app.cli channels

brief:
	$(BIN)/python -m app.cli brief

site:
	$(BIN)/python -m app.cli site

run:
	$(BIN)/python -m app.cli run

api:
	$(BIN)/python -m app.cli serve-api

web:
	$(BIN)/python -m app.cli serve-web

doctor:
	$(BIN)/python -m app.cli doctor

docker-demo:
	docker compose --profile demo up -d --build

docker-full:
	docker compose --profile full up -d --build

clean:
	rm -rf $(VENV) .pytest_cache .ruff_cache data site/briefs site/channels site/signals site/index.html
