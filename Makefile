# Canonical wrappers for the Docker and uv dev workflows.
# Run `make` (or `make help`) for the full list.

.DEFAULT_GOAL := help

# Extras baked into the image at build time. The compose file reads this
# via `args: EXTRAS: $${VOCAL_EXTRAS:-web}`, so setting the env var here
# flows through to `uv sync --extra ...` inside the builder stage.
# Override per-invocation, e.g. `make up EXTRAS=web` for a minimal image.
EXTRAS ?= web,transcribe,neural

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

## Local uv — contributor path

.PHONY: sync
sync: ## Install all extras (web, transcribe, neural)
	uv sync --extra web --extra transcribe --extra neural

.PHONY: dev-serve
dev-serve: ## Run the web UI locally (needs `make sync` first)
	PYTHONPATH=$(CURDIR) uv run vocal-analyzer serve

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
		/^[a-zA-Z_-]+:.*## / { printf "  %-10s %s\n", $$1, $$2 }' $(MAKEFILE_LIST)
