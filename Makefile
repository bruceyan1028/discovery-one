PY ?= python3.13
VENV ?= .venv
BIN := $(VENV)/bin
UV ?= uv
SITE_DIR ?= site
# the workbench's frontend source (vendor 在 web/，React + Vite；构建需要 Node 22)
SAFELIGHT_DIR ?= web

.PHONY: help install dev test lint seed seed-full demo-full collect analyze channels brief site web-app run api web doctor health docker-demo docker-full clean

help:
	@echo "install     Create .venv and install the project with dev extras"
	@echo "dev         Install and run the full demo pipeline into SQLite"
	@echo "demo-full   Build the 113-source full example site"
	@echo "test        Run the test suite"
	@echo "lint        Run ruff"
	@echo "seed        Load demo sources, channels, taxonomy and synthetic signals"
	@echo "seed-full   Load the 113-source full example profile"
	@echo "collect     Fetch all enabled sources (network)"
	@echo "analyze     Run taxonomy tagging over unanalysed signals"
	@echo "channels    Recompute channel membership"
	@echo "brief       Build the daily brief"
	@echo "site        Regenerate the static site"
	@echo "web-app     Build the Safelight workbench into $(SITE_DIR)/app (needs Node)"
	@echo "run         collect + analyze + channels + brief + site"
	@echo "api         Serve the REST API on :8080"
	@echo "web         Serve the static site on :8000"
	@echo "doctor      Run environment self-checks"
	@echo "health      Show source-level collection health"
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

seed-full:
	SOURCES_FILE=seeds/sources.full.json CHANNELS_FILE=seeds/channels.full.json DATA_FILE=seeds/data.full.json $(BIN)/python -m app.cli seed

demo-full:
	SOURCES_FILE=seeds/sources.full.json CHANNELS_FILE=seeds/channels.full.json DATA_FILE=seeds/data.full.json $(BIN)/python -m app.cli demo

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

web-app:
	cd $(SAFELIGHT_DIR) && (test -d node_modules || npm ci)
	cd $(SAFELIGHT_DIR) && npm run build
	rm -rf $(SITE_DIR)/app
	mkdir -p $(SITE_DIR)/app
	cp -R $(SAFELIGHT_DIR)/dist/. $(SITE_DIR)/app/
	rm -rf $(SITE_DIR)/app/data $(SITE_DIR)/app/safelight.html

run:
	$(BIN)/python -m app.cli run

api:
	$(BIN)/python -m app.cli serve-api

web:
	$(BIN)/python -m app.cli serve-web

doctor:
	$(BIN)/python -m app.cli doctor

health:
	$(BIN)/python -m app.cli sources health --fail-only

docker-demo: web-app
	docker compose --profile demo up -d --build

docker-full: web-app
	docker compose --profile full up -d --build

clean:
	rm -rf $(VENV) .pytest_cache .ruff_cache data site/briefs site/channels site/signals site/index.html site/api.html site/sources.html site/sources.json site/channels.html site/channels.json site/assets/source-manager.js site/assets/source-manager.css site/assets/channel-studio.js site/assets/channel-studio.css site/assets/sidebar.js site/assets/sidebar.css
