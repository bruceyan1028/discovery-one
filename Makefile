PY ?= python3.13
VENV ?= .venv
BIN := $(VENV)/bin
UV ?= uv
SITE_DIR ?= site
# the workbench's frontend source (vendor 在 web/，React + Vite；构建需要 Node 22)
WEB_DIR ?= web

.PHONY: help install dev test lint seed seed-full demo-full collect analyze channels brief export web-app web-dev-assets run api doctor health docker-demo docker-full clean

help:
	@echo "install     Create .venv and install the project with dev extras"
	@echo "dev         Install and run the full demo pipeline into SQLite"
	@echo "demo-full   Build the 113-source full example profile"
	@echo "test        Run the test suite"
	@echo "lint        Run ruff"
	@echo "seed        Load demo sources, channels, taxonomy and synthetic signals"
	@echo "seed-full   Load the 113-source full example profile"
	@echo "collect     Fetch all enabled sources (network)"
	@echo "analyze     Run taxonomy tagging over unanalysed signals"
	@echo "channels    Recompute channel membership"
	@echo "brief       Build the daily brief"
	@echo "export      Write the workbench snapshot (site/data/discovery-one.json)"
	@echo "web-app     Build the Discovery One workbench into $(SITE_DIR)/app (needs Node)"
	@echo "web-dev-assets  Rebuild the dev workbench while preserving its snapshots and media"
	@echo "run         collect + analyze + channels + brief"
	@echo "api         Serve the REST API on :8080"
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

export:
	$(BIN)/python -m app.cli export

web-app:
	cd $(WEB_DIR) && (test -d node_modules || npm ci)
	cd $(WEB_DIR) && npm run build
	rm -rf $(SITE_DIR)/app
	mkdir -p $(SITE_DIR)/app
	cp -R $(WEB_DIR)/dist/. $(SITE_DIR)/app/
	rm -f $(SITE_DIR)/discovery-one.html

web-dev-assets:
	cd "$(WEB_DIR)" && (test -d node_modules || npm ci)
	$(PY) scripts/build_dev_assets.py --web "$(WEB_DIR)" --site "$(SITE_DIR)"

run:
	$(BIN)/python -m app.cli run

api:
	$(BIN)/python -m app.cli serve-api

doctor:
	$(BIN)/python -m app.cli doctor

health:
	$(BIN)/python -m app.cli sources health --fail-only

docker-demo: web-app
	docker compose --profile demo up -d --build

docker-full: web-app
	docker compose --profile full up -d --build

clean:
	rm -rf $(VENV) .pytest_cache .ruff_cache data $(SITE_DIR)/app
