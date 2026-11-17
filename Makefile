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
SUITE ?= public-seed
BENCH_SUBSET ?= all
CORRIDOR ?= off
RUNS ?= 10
TIMING_OUTPUT ?= .timings/verify.ndjson
CACHE_STATE ?= warm
PYTEST_WORKERS ?= 8
PYTEST_MARKERS ?= not performance
# The source revision a Docker image stamps into its wheel (scripts/hatch_build.py).
REVISION = $(shell git rev-parse HEAD 2>/dev/null)
# uv builds the Rust binding (rust/crates/vocal-core-py) whenever a sync finds its sources
# changed, so every target finds the cargo that rustup installs into $(CARGO_HOME)/bin.
CARGO_HOME ?= $(HOME)/.cargo
export PATH := $(CARGO_HOME)/bin:$(PATH)

## Docker — recommended path

.PHONY: up
up: ## Build and start the web UI (detached) at http://localhost:8642
	VOCAL_EXTRAS=$(EXTRAS) VOCAL_ANALYZER_REVISION=$(REVISION) docker compose up -d --build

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
	VOCAL_EXTRAS=$(EXTRAS) VOCAL_ANALYZER_REVISION=$(REVISION) docker compose build

.PHONY: rebuild
rebuild: ## Rebuild the image from scratch (no cache)
	VOCAL_EXTRAS=$(EXTRAS) VOCAL_ANALYZER_REVISION=$(REVISION) docker compose build --no-cache

.PHONY: nuke
nuke: ## Stop and DELETE all volumes (sessions, config, model cache)
	docker compose down -v

.PHONY: warm-whisper
warm-whisper: ## Pre-download faster-whisper weights into the Docker cache volume (MODEL=small)
	docker compose run --rm --no-deps vocal-analyzer \
		vocal-analyzer warm-whisper --model $(MODEL)

## Local uv — contributor path

.PHONY: sync
sync: ## Install all extras and test dependencies (web, transcribe, neural, docs) and build the Rust binding
	uv sync --extra web --extra transcribe --extra neural --group docs --group anchors

.PHONY: dev-serve
dev-serve: web-build ## Run the web UI locally (needs `make sync` first)
	uv run vocal-analyzer serve

## Personal server — run natively at login, reach it from your other devices

.PHONY: service-install
service-install: ## Install or update + (re)start the login service: npm ci, frontend build, native serve on 127.0.0.1:8642
	$(MAKE) web-install
	$(MAKE) web-build
	scripts/install_service.sh

.PHONY: service-uninstall
service-uninstall: ## Stop + remove the launchd user service
	scripts/install_service.sh --uninstall

REV ?= origin/main

.PHONY: service-deploy
service-deploy: ## Deploy REV (default origin/main) to the slot-a/slot-b service; rolls back on failure (docs/deploy/personal-server.md)
	scripts/deploy_service.sh "$(REV)"

.PHONY: service-backup
service-backup: ## Export a .vab from the running service into the nightly backups folder, keeping the newest 7
	scripts/backup_service.sh

.PHONY: tailnet-on
tailnet-on: ## Expose the local server to your tailnet over HTTPS (see docs/user/en/remote-access.md)
	scripts/tailnet.sh on

.PHONY: tailnet-off
tailnet-off: ## Stop exposing the server to the tailnet
	scripts/tailnet.sh off

## Front-end assets (Vite modules + Tailwind CSS)

# Targets that run the front-end toolchain install it first, and again whenever
# package-lock.json changes. `npm ci` rewrites node_modules/.package-lock.json.
NODE_DEPS := node_modules/.package-lock.json

$(NODE_DEPS): package-lock.json
	npm ci

# jsdom for the DOM tests, in tests/web_golden. web-test imports it directly; the
# pytest DOM tests skip without it unless VOCAL_REQUIRE_GOLDEN=1. Every target that
# runs those tests installs it (again whenever the lockfile changes), and the pytest
# targets set the variable, so a local gate runs them as CI does.
GOLDEN_DEPS := tests/web_golden/node_modules/.package-lock.json

$(GOLDEN_DEPS): tests/web_golden/package-lock.json
	npm ci --prefix tests/web_golden

.PHONY: web-install
web-install: ## Install front-end build dependencies
	npm ci

.PHONY: web-build
web-build: $(NODE_DEPS) ## Build the frontend (Tailwind CSS, then Vite) for FastAPI and root-hosted static delivery
	npm run build

.PHONY: web-typecheck
web-typecheck: $(NODE_DEPS) ## Strict-check migrated TypeScript modules
	npm run typecheck

.PHONY: web-test
web-test: $(NODE_DEPS) $(GOLDEN_DEPS) ## Run the node test files (tests/test_web/*.test.ts and *.test.mjs)
	node_modules/.bin/tsx --test tests/test_web/*.test.ts tests/test_web/*.test.mjs

.PHONY: check-contracts
check-contracts: $(NODE_DEPS) ## Verify the generated application validators, types, acoustic constants and job diagram match their sources
	node web/app/application/generate.mjs --check
	uv run python scripts/generate_acoustics_ts.py --check
	uv run python scripts/dump_job_edges.py --check

.PHONY: web-e2e-install
web-e2e-install: ## Install the Playwright browsers that web-e2e uses
	node_modules/.bin/playwright install chromium firefox webkit

.PHONY: web-e2e
web-e2e: ## Test an assembled browser release in Chromium, Firefox and WebKit (E2E_ARGS=--project=chromium)
	node_modules/.bin/playwright test -c tests/e2e $(E2E_ARGS)

.PHONY: web-e2e-runtime
web-e2e-runtime: ## Product checks with the real acoustic runtime in Chromium and Firefox (E2E_RUNTIME_DIR=distribution or E2E_RELEASE=assembled release)
	node_modules/.bin/playwright test -c tests/e2e/runtime $(E2E_ARGS)

.PHONY: ui-gallery
ui-gallery: ## Shoot every page and state at 390/1280/1920 px, dark and light, from a copy of DATA into OUT (MIC=<wav>)
	node scripts/ui-gallery.mjs --data "$(DATA)" --out "$(OUT)" $(if $(MIC),--mic "$(MIC)")

.PHONY: web-dev
web-dev: $(NODE_DEPS) ## Run Vite with API/docs proxy to the local server on port 8642
	npm run dev

.PHONY: web-preview
web-preview: $(NODE_DEPS) ## Preview the static production bundle
	npm run preview

.PHONY: css-watch
css-watch: $(NODE_DEPS) ## Rebuild the CSS bundle on every change (dev loop)
	npm run css:watch

.PHONY: fonts
fonts: $(NODE_DEPS) ## Re-copy self-hosted fonts from node_modules into static/fonts
	npm run fonts

.PHONY: test
test: web-build $(GOLDEN_DEPS) ## Run the test suite in parallel (pytest-xdist)
	VOCAL_REQUIRE_GOLDEN=1 uv run pytest -q -m "$(PYTEST_MARKERS)" -n $(PYTEST_WORKERS) --dist loadgroup

.PHONY: test-serial
test-serial: web-build $(GOLDEN_DEPS) ## Run the test suite serially (escape hatch for debugging)
	VOCAL_REQUIRE_GOLDEN=1 uv run pytest -q -m "not performance"

.PHONY: test-perf
test-perf: ## Run sustained timing/scaling contracts outside the ordinary gate
	uv run pytest -q -m performance

.PHONY: lint
lint: ## Lint src/, tests/, benchmarks/
	uv run ruff check src tests benchmarks

.PHONY: typecheck
typecheck: ## Run mypy across the whole package
	uv run mypy src/vocal_analyzer

REPO_GATES_SHA := $(shell sed -n 's/^version *= *"\([0-9a-f]\{40\}\)".*/\1/p' .repo-gates.toml)
REPO_GATES := uvx --from git+https://github.com/sophieships/repo-gates@$(REPO_GATES_SHA) repo-gates
BASE_REF ?= origin/main

.PHONY: gates
gates: ## Guard, file-size cap and PR size against BASE_REF
	$(REPO_GATES) guard --base $(BASE_REF)
	$(REPO_GATES) file-size --range $(BASE_REF) HEAD
	$(REPO_GATES) size --base $(BASE_REF)

METRICS_BASELINE := $(shell sed -n 's/^baseline *= *"\(.*\)".*/\1/p' .repo-gates.toml)
# The source files the metric tools can read from disk under the measured paths in
# .repo-gates.toml, as git pathspecs: jscpd reads .pyi with .py and .mts and .cts with
# .ts, madge reads .tsx, and knip reads every JavaScript and TypeScript extension.
METRICS_SOURCES := $(foreach dir,src/vocal_analyzer benchmarks,'$(dir)/*.py' '$(dir)/*.pyi') \
	$(foreach ext,ts tsx mts cts js jsx mjs cjs,'web/app/*.$(ext)')

.PHONY: metrics-ratchet
metrics-ratchet: ## Fail when an architecture metric is worse than the committed baseline
	$(REPO_GATES) metrics check

# tighten keeps the recorded mutation scores and stamps the baseline with HEAD. The
# stamp is then set to the last commit that changed anything but the baseline, the
# tree that was measured, so the run after committing the baseline writes the same file.
# That lookup needs full history, and the tools read the working tree, with its
# uncommitted edits and its untracked and ignored files, which CI never sees; so the
# target refuses a shallow clone, uncommitted changes to tracked files, and stray sources.
.PHONY: metrics-baseline
metrics-baseline: ## Move the metrics baseline to every metric that improved at HEAD
	@if [ "$$(git rev-parse --is-shallow-repository)" = true ]; then \
		echo "metrics-baseline: this clone is shallow; the baseline's commit stamp needs full history (git fetch --unshallow)." >&2; \
		exit 1; \
	fi
	@changed="$$(git status --porcelain --untracked-files=no -- . ':(exclude)$(METRICS_BASELINE)')"; \
	if [ -n "$$changed" ]; then \
		printf 'metrics-baseline: commit or set aside these changes first; the baseline is stamped with a commit, and CI measures that commit:\n%s\n' "$$changed" >&2; \
		exit 1; \
	fi
	@stray="$$(git ls-files --others -- $(METRICS_SOURCES))"; \
	if [ -n "$$stray" ]; then \
		printf 'metrics-baseline: these untracked or ignored files would be measured, but CI never sees them; move them out of the checkout first:\n%s\n' "$$stray" >&2; \
		exit 1; \
	fi
	$(REPO_GATES) metrics tighten
	perl -pi -e "s/^ \"commit\": \"[0-9a-f]{40}\"/ \"commit\": \"$$(git log -1 --format=%H -- . ':(exclude)$(METRICS_BASELINE)')\"/" $(METRICS_BASELINE)

# Import contracts. Python's carry a known-violation list, .importlinter's ignore_imports
# (import-linter fails on an entry that no longer matches), which can only shrink. The
# web/app contracts have none: any dependency-cruiser violation fails.
.PHONY: fitness
fitness: $(NODE_DEPS) ## Check the Python import contracts against their known violations and the TypeScript ones strictly
	PYTHONPATH=src:. uv run lint-imports
	node_modules/.bin/depcruise --config web/.dependency-cruiser.cjs --ts-config tsconfig.json \
		--output-type err-long web/app

# CI's lint-and-test installs no extras. Collecting the suite with that dependency set, in
# its own environment, fails on a test module that imports a package only an extra brings.
CI_ENV := .venv-ci

.PHONY: check-ci-imports
check-ci-imports: ## Collect the test suite with CI's dependency set (no extras) in .venv-ci
	@UV_PROJECT_ENVIRONMENT=$(CI_ENV) uv sync --quiet --dev --group docs
	@UV_PROJECT_ENVIRONMENT=$(CI_ENV) uv run --no-sync pytest --collect-only -qq -p no:cacheprovider \
		> $(CI_ENV)/collect.log 2>&1 || { cat $(CI_ENV)/collect.log; exit 1; }
	@echo "check-ci-imports: the suite collects with CI's dependency set"

# The test lane is the one CI's lint-and-test picks for the diff since BASE_REF, uncommitted
# and untracked files included: scripts/ci_changes.py prints ui=false for a science-only diff.
.PHONY: verify
verify: check-hooks gates lint typecheck fitness check-contracts check-ci-imports ## Run standard local verification
	@if [ "$$(EVENT_NAME=pull_request BASE_SHA=$(BASE_REF) python3 scripts/ci_changes.py | sed -n 's/^ui=//p')" = false ]; then \
		echo "verify: only science code changed since $(BASE_REF); skipping web-typecheck, web-test and the frontend tests"; \
		$(MAKE) test PYTEST_MARKERS="not performance and not frontend"; \
	else \
		$(MAKE) web-typecheck web-test test; \
	fi

.PHONY: verify-benchmark
verify-benchmark: ## Run repeated verification with timing/inventory telemetry (RUNS=10)
	uv run python scripts/verify_benchmark.py \
		--runs $(RUNS) \
		--lane verify \
		--cache-state $(CACHE_STATE) \
		--output $(TIMING_OUTPUT) \
		-- $(MAKE) verify

.PHONY: ci
ci: lint typecheck fitness web-typecheck web-build web-test check-contracts bench-audit check-openapi test ## Run local equivalent of the GitHub Actions PR checks

.PHONY: test-coverage
test-coverage: web-build $(GOLDEN_DEPS) ## Run tests with coverage summary
	VOCAL_REQUIRE_GOLDEN=1 uv run pytest -m "not performance" -n $(PYTEST_WORKERS) --dist loadgroup --cov --cov-report=xml:coverage.xml --cov-report=term-missing -q

.PHONY: audit-deps
audit-deps: ## Check the locked dependencies (all extras, dev and docs) for known vulnerabilities
	@tmp=$$(mktemp) && \
	trap 'rm -f "$$tmp"' EXIT && \
	uv export --frozen --format requirements-txt --no-emit-project --no-emit-package vocal-analyzer-core --all-extras --group docs -o "$$tmp" >/dev/null && \
	uvx pip-audit@2.10.1 -r "$$tmp" --disable-pip --require-hashes

.PHONY: check-openapi
check-openapi: ## Verify the committed OpenAPI artifact is current
	uv run python scripts/dump_openapi.py /tmp/vocal-analyzer-openapi.json
	diff -u docs/api/openapi.json /tmp/vocal-analyzer-openapi.json

.PHONY: transcription-smoke
transcription-smoke: ## Transcribe a committed fixture with faster-whisper tiny
	uv sync --inexact --extra transcribe
	uv run --no-sync python -c "from pathlib import Path; from vocal_analyzer.engine.transcription import transcribe_audio; result = transcribe_audio(Path('spikes/fixtures/cmu-slt-a0001.wav'), model_name='tiny'); assert result.full_text, 'faster-whisper returned an empty transcript'; assert result.segments, 'faster-whisper returned no word segments'; print(f'OK: {len(result.segments)} segments')"

.PHONY: bench
bench: ## Run the benchmark harness (BENCH_ARGS accepts suite/corridor options)
	uv run python -m benchmarks.run $(BENCH_ARGS)

.PHONY: bench-compare
bench-compare: ## Run a suite and compare it to the registry baseline (SUITE=public-seed CORRIDOR=off)
	@command -v jq >/dev/null 2>&1 || { echo "bench-compare requires jq"; exit 1; }
	@tmp=$$(mktemp) && \
	trap 'rm -f "$$tmp"' EXIT && \
	baseline=$$(uv run python -c 'import sys; from benchmarks.suites import latest_blessed_baseline, registry_key; suite, corridor = sys.argv[1:]; name = latest_blessed_baseline(suite, corridor=corridor); sys.exit(f"No blessed baseline for registry key {registry_key(suite, corridor=corridor)!r}.") if name is None else print(name)' $(SUITE) $(CORRIDOR)) && \
	uv run python -m benchmarks.run --suite $(SUITE) --subset $(BENCH_SUBSET) --corridor $(CORRIDOR) --json > "$$tmp" && \
	run_dir=$$(jq -er .run_dir "$$tmp") && \
	uv run python -m benchmarks.compare against-baseline "$$run_dir" "$$baseline" --suite $(SUITE) --subset $(BENCH_SUBSET) --exit-nonzero-on-fail && \
	uv run python -m benchmarks.validation_report "$$run_dir"

.PHONY: bench-smoke
bench-smoke: SUITE=public-seed
bench-smoke: BENCH_SUBSET=smoke
bench-smoke: bench-compare ## Run hosted-style public benchmark smoke and baseline compare

.PHONY: bench-gold
bench-gold: SUITE=gold-standard
bench-gold: BENCH_SUBSET=all
bench-gold: bench-compare ## Run gold-standard benchmark, compare, and write validation report

.PHONY: bench-robustness
bench-robustness: SUITE=public-seed
bench-robustness: BENCH_SUBSET=robustness
bench-robustness: bench-compare ## Run recording-stressor robustness subset and warning contracts

.PHONY: bench-corridor
bench-corridor: SUITE=sustained-vowel
bench-corridor: BENCH_SUBSET=all
bench-corridor: CORRIDOR=on
bench-corridor: bench-compare ## Run sustained-vowel with the formant-ceiling search on and compare to its corridor-on baseline

.PHONY: bench-repeatability
bench-repeatability: ## Measure headline-metric spread across re-encodes of the public corpus (takes minutes)
	uv run python -m benchmarks.repeatability --output benchmarks/.artifacts/repeatability.json $(REPEATABILITY_ARGS)

.PHONY: bench-no-change
bench-no-change: ## SEM and MDC95 per displayed metric from unchanged-voice recordings (NO_CHANGE_ARGS="--workers 6")
	uv run python -m benchmarks.no_change --output benchmarks/.artifacts/no-change.json $(NO_CHANGE_ARGS)

include benchmarks/resonance_scale/resonance_scale.mk

.PHONY: bench-tube-truth
bench-tube-truth: ## Render the tube-model corpus and tabulate saved-analysis error against its true resonances (takes minutes)
	uv run python -m benchmarks.tube.report --output benchmarks/.artifacts/tube-truth $(TUBE_TRUTH_ARGS)

.PHONY: bench-neural-pitch
bench-neural-pitch: ## Score the SwiftF0 pitch candidate beside shipped pitch (NEURAL_PITCH_ARGS="--take ID=PATH ...")
	uv run --extra neural --group pitch-bench python -m benchmarks.neural_pitch $(NEURAL_PITCH_ARGS)

.PHONY: bench-ptdb-expansion
bench-ptdb-expansion: ## Score 400 PTDB-TUG rows with EGG screening; downloads about 600 MB (PTDB_EXPANSION_ARGS="--workers 3")
	uv run python -m benchmarks.ptdb_expansion $(PTDB_EXPANSION_ARGS)

.PHONY: bench-phone-aligner
bench-phone-aligner: ## Score phone aligners on LibriSpeech test-clean; downloads about 1.2 GB (PHONE_ALIGNER_ARGS="--per-speaker 20")
	uv run --extra transcribe --extra neural python -m benchmarks.phone_aligner.run $(PHONE_ALIGNER_ARGS)

.PHONY: bench-audit
bench-audit: ## Validate registry-pinned baseline bundles and provenance
	uv run python -m benchmarks.baseline_audit

.PHONY: docs
docs: ## Build the user-facing docs site from Markdown
	uv run --group docs python scripts/build_docs.py

.PHONY: docs-browser
docs-browser: ## Build the browser release's docs, without installed-only pages, into DOCS_OUTPUT
	$(if $(DOCS_OUTPUT),,$(error Set DOCS_OUTPUT to the directory to build the browser docs into))
	uv run --only-group docs python scripts/build_docs.py --version browser --output "$(DOCS_OUTPUT)"

.PHONY: openapi
openapi: ## Regenerate the committed OpenAPI schema
	uv run python scripts/dump_openapi.py docs/api/openapi.json

.PHONY: favicon
favicon: ## Regenerate the committed app icon family (needs librsvg)
	uv run python scripts/build_favicon.py

.PHONY: web-golden-install
web-golden-install: ## Install jsdom for DOM-level analyzer golden tests
	npm ci --prefix tests/web_golden

.PHONY: sample-recording
sample-recording: ## Regenerate the sample recording's reading (web/app/sample/reading.json) with the engine and Whisper
	uv run python scripts/make_sample_recording.py

.PHONY: web-golden-update
web-golden-update: $(NODE_DEPS) $(GOLDEN_DEPS) ## Regenerate the analyzer and adaptive-target DOM goldens (review the diff!)
	UPDATE_GOLDEN=1 uv run pytest tests/test_web/test_dom_golden.py
	UPDATE_GOLDEN=1 node_modules/.bin/tsx --test tests/test_web/practice-target-golden.test.mjs

.PHONY: hooks
hooks: ## Enable repo git hooks for this clone
	git config core.hooksPath .githooks

.PHONY: check-hooks
check-hooks: ## Warn if repo git hooks are not enabled
	@if [ "$$(git config --get core.hooksPath || true)" != ".githooks" ]; then \
		echo "Warning: repo hooks are not enabled. Run 'make hooks' to enable .githooks."; \
	fi

# The Rust estimator core's targets.
include rust/rust.mk
include web/deploy/deploy.mk

## Help

.PHONY: help
help: ## Show this help
	@awk 'BEGIN {FS = ":.*## "} \
		/^## / { sub(/^## /, ""); printf "\n%s\n", $$0; next } \
		/^[a-zA-Z_-]+:.*## / { printf "  %-12s %s\n", $$1, $$2 }' $(MAKEFILE_LIST)

.PHONY: service-verify
service-verify: ## Verify the running service rejects unauthenticated writes
	uv run python scripts/verify_service.py

.PHONY: bench-sensitivity
bench-sensitivity: ## Run registered synthetic sensitivity diagnostics (requires published freeze)
	uv run python -m benchmarks.sensitivity $(SENSITIVITY_ARGS)

CONTRACT_TEST_PATHS ?= tests/test_web/contract_conformance
.PHONY: test-contract test-contract-sweep
test-contract: ## Run the reproducible OpenAPI contract regression package
	CONTRACT_PROFILE=regression uv run pytest -q -rs -n $(PYTEST_WORKERS) --dist loadgroup $(CONTRACT_TEST_PATHS)

test-contract-sweep: ## Explore the OpenAPI contract (CONTRACT_EXAMPLES defaults to 200)
	CONTRACT_PROFILE=sweep uv run pytest -q -s -rs $(CONTRACT_TEST_PATHS)
