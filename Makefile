# Canonical wrappers for the Docker and uv dev workflows.
# Run `make` (or `make help`) for the full list.

.DEFAULT_GOAL := help

# Extras baked into the image at build time. compose.yml passes this
# through to the builder as a build-arg, which then drives `uv sync
# --extra ...`. Precedence: `make up EXTRAS=web` (Make variable) beats
# `VOCAL_EXTRAS=web make up` (env var) beats the default below.
DEFAULT_EXTRAS := web,transcribe,neural
EXTRAS ?= $(or $(VOCAL_EXTRAS),$(DEFAULT_EXTRAS))
MODEL ?= small

## Docker — recommended path

.PHONY: up
up: ## Build and start the web UI (detached) at http://localhost:8642
	VOCAL_EXTRAS=$(EXTRAS) docker compose up -d --build

.PHONY: down
down: ## Stop the container (keeps named volumes)
	docker compose down

.PHONY: logs
logs: ## Follow container logs
	docker compose logs -f

.PHONY: shell
shell: ## Open a bash shell inside the running container
	docker compose exec vocal-analyzer bash

.PHONY: build
build: ## Build the image without starting it
	VOCAL_EXTRAS=$(EXTRAS) docker compose build

.PHONY: rebuild
rebuild: ## Rebuild the image from scratch (no cache)
	VOCAL_EXTRAS=$(EXTRAS) docker compose build --no-cache

.PHONY: nuke
nuke: ## Stop and DELETE all volumes (sessions, config, model cache)
	docker compose down -v

.PHONY: warm-whisper
warm-whisper: ## Pre-download faster-whisper weights into the Docker cache volume (MODEL=small)
	docker compose run --rm --no-deps -e WHISPER_MODEL=$(MODEL) vocal-analyzer \
		python -c "import os, huggingface_hub; huggingface_hub.snapshot_download(f\"Systran/faster-whisper-{os.environ['WHISPER_MODEL']}\")"

.PHONY: warm-whisper-openai
warm-whisper-openai: ## Pre-download openai-whisper weights (needs image built with EXTRAS=...,transcribe-openai)
	docker compose run --rm --no-deps -e WHISPER_MODEL=$(MODEL) vocal-analyzer \
		python -c "import os, whisper; whisper.load_model(os.environ['WHISPER_MODEL'])"

## Local uv — contributor path

.PHONY: sync
sync: ## Install all extras (web, transcribe, neural)
	uv sync --extra web --extra transcribe --extra neural

.PHONY: dev-serve
dev-serve: ## Run the web UI locally (needs `make sync` first)
	uv run vocal-analyzer serve

.PHONY: test
test: ## Run the test suite
	uv run pytest -q

.PHONY: lint
lint: ## Lint src/, tests/, benchmarks/
	uv run ruff check src tests benchmarks

.PHONY: bench
bench: ## Run the benchmark harness (takes 5-10 min)
	uv run python -m benchmarks.run

## Help

.PHONY: help
help: ## Show this help
	@awk 'BEGIN {FS = ":.*## "} \
		/^## / { sub(/^## /, ""); printf "\n%s\n", $$0; next } \
		/^[a-zA-Z_-]+:.*## / { printf "  %-12s %s\n", $$1, $$2 }' $(MAKEFILE_LIST)
