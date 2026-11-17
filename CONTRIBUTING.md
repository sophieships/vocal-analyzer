# Contributing

This file is the one setup and verification path for people and agents. Repository
rules for agents are in `AGENTS.md` (`CLAUDE.md` only imports it, so edit `AGENTS.md`).
`make help` lists every target.

## Prerequisites

- Python 3.11 or later (`requires-python` in `pyproject.toml`)
- [uv](https://docs.astral.sh/uv/)
- The Rust toolchain `rust/rust-toolchain.toml` pins, and a C compiler for linking it:
  `make sync` builds the live analyzer's binding (`rust/crates/vocal-core-py`) with it.
  Install rustup, then the pinned toolchain from `rust/`:
  `curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal --default-toolchain none`, then `cd rust && ~/.cargo/bin/rustup toolchain install`.
  Make targets find cargo in `$CARGO_HOME/bin` (default `~/.cargo/bin`).
- Node.js 24 and npm (the front-end build, TypeScript checks, node tests and DOM goldens)
- ffmpeg, for the benchmark codec controls (`benchmarks/controls.py`), `make bench-smoke`
  and `make bench-repeatability`; the unit tests mock it
- jq, for `make bench-compare` and the targets built on it (`bench-smoke`, `bench-gold`,
  `bench-robustness`, `bench-corridor`)
- Playwright browsers, for the end-to-end tests: `make web-e2e-install`
- shellcheck, if you change `scripts/*.sh` (CI runs it)
- Docker with Compose, only for `make up` and the packaged-docs check

## Set up

```bash
make sync          # uv sync with the web, transcribe and neural extras and the docs and anchors groups;
                   # builds the Rust binding, and rebuilds it whenever rust/ changes
make web-install   # npm ci for the front-end toolchain
make hooks         # once per clone: enable .githooks/
```

Never run `uv sync --extra <one>` on its own: uv removes every extra you do not name, so
transcription and speaker similarity silently stop working. `uv run vocal-analyzer doctor`
reports which optional capabilities are installed.

The pre-commit hook rebuilds the user guide when its sources change, checks the OpenAPI
artifact when API sources change, and runs Ruff when Python, workflow, `pyproject.toml` or
`Makefile` files change.

## Verify

```text
make static  gates (guard, file-size cap, PR size against BASE_REF), Ruff, mypy, import-contract
             fitness, contract check and tsc. The pre-push hook runs it.
make verify  check-hooks, make static, a collection of the suite with CI's dependency set, and
             the test files changed since BASE_REF. Run it before a push.
make ci      Ruff, mypy, tsc, Vite build, node tests, contract check, CSS bundle check, baseline
             audit, OpenAPI check, and pytest in parallel without the performance tests.
GitHub CI    runs the suite once per ready pull-request head, with shellcheck, Playwright e2e
             (make web-e2e) and a Docker packaged-docs check. `CI success` is the gate.
```

Run `make verify` before every push, and the tests that cover your change with
`make test TEST_PATHS=...`. `make ci` reproduces a CI failure locally; run it when you
change `.github/`, the Makefile's CI targets, the OpenAPI schema or baselines. Two realtime performance tests are
timing-sensitive and can fail under parallel load; rerun a failure alone before treating it
as a regression. Any process other than pytest that must not touch your real sessions (a
script, an ad-hoc server, a subagent) needs `VOCAL_ANALYZER_DATA_DIR` and
`VOCAL_ANALYZER_CONFIG_DIR` pointed at a temporary directory; pytest isolates itself.

| Workflow | Local equivalent |
| --- | --- |
| `ci.yml` | `make ci`, plus `make web-e2e`; `make test-coverage` for the scheduled/manual 3.11 leg |
| `benchmark-smoke.yml` (pull requests, skipped on drafts) | `make bench-smoke` |
| `transcription-smoke.yml` | `make transcription-smoke` |
| `benchmark-baselines.yml` (weekly) | `make bench-gold`, `make bench-robustness`, `make bench-compare SUITE=sustained-vowel`, `make bench-corridor` |
| `pvqd-pilot-baseline.yml` (weekly, manual) | `uv run python -m benchmarks.run --suite pvqd-pilot --json` |
| `browser-runtime.yml`, `browser-pages.yml` | [docs/deploy/browser-pages-release.md](docs/deploy/browser-pages-release.md) |
| `dependency-audit.yml` (weekly) | `make audit-deps` |

### If you changed X, also run Y

| Change | Focused check |
| --- | --- |
| Engine or model logic | Matching `tests/test_engine/*` or `tests/test_models/*`; follow `.claude/skills/metric-change/SKILL.md` for any metric |
| CLI command or renderer | Matching `tests/test_cli/*` |
| Web API or DTOs | Matching `tests/test_web/*`; `make openapi` and commit `docs/api/openapi.json` |
| Web UI (`web/app/`, `index.html`) | Follow `.claude/skills/web-dom-tests/SKILL.md`; look at it in `make dev-serve` |
| CSS (`web/ui-src/`) | `make web-build`, or `make css-watch` beside `make web-dev` |
| User guide | `make docs` and `uv run pytest tests/test_web/test_docs_content.py` |
| Benchmarks, tolerances or baselines | Targeted `tests/test_benchmarks/*` and [BENCHMARKS.md](BENCHMARKS.md); a full suite takes minutes, so run it in the background |
| Makefile, hooks or scripts | `make help`, `bash -n .githooks/pre-commit`, `shellcheck scripts/*.sh` |

Branch coverage runs on the Python 3.11 leg of the weekly and manual `ci.yml` runs of main.
Pull requests skip it because it added 54% to their test step. Run `make test-coverage`
locally when a change adds or removes branches; it and the scheduled leg share `fail_under`
in `pyproject.toml` (86%, one point below the 87.26% measured on 2026-07-11). When coverage
rises by a whole point, raise the floor in the same pull request; never lower it to admit
untested code.

`dependency-audit.yml` runs `make audit-deps` (pip-audit over the locked dependencies of
every extra plus the dev and docs groups) every Wednesday and on manual dispatch. Until
2026-11-11 it is informational: findings show in the job log without failing the run.
On that date, remove `continue-on-error` from its audit step so findings fail the run.

## Front-end development

The UI is strict TypeScript in `web/app/`, built by Vite (`vite.config.ts`) from the page
shell `src/vocal_analyzer/web/static/index.html` into `src/vocal_analyzer/web/build/`,
which FastAPI serves. Studio code is in `web/app/studio/`. Tailwind sources are in
`web/ui-src/`; `npm run build` compiles them to `src/vocal_analyzer/web/static/dist/app.css`
(ignored by git) before Vite runs.

- `make dev-serve` builds the UI and starts the server on port 8642.
- `make web-dev` runs Vite alongside it and proxies `/api` and `/docs` to port 8642
  (`VOCAL_ANALYZER_API_URL` selects another backend).
- The server refuses to start when `src/vocal_analyzer/web/build/` is missing or, in a
  source checkout, was built from different front-end sources (for example after a
  `git pull`); the error names `make web-build`.
- `VITE_APPLICATION_MODE=browser npm run build` builds the browser version instead; its
  release process is [docs/deploy/browser-pages-release.md](docs/deploy/browser-pages-release.md).
- Wheels include the built front end. Building a wheel or installing from an sdist runs
  Vite, so it needs Node.js 24, npm and access to the npm registry.

`prototypes/` holds the static HTML mock-ups of the four surfaces (Home, Studio, Practice,
Settings) that the redesign was built from. They are design reference only: nothing builds,
serves or tests them, and [docs/design/design-system.md](docs/design/design-system.md)
records where the shipped UI deliberately differs.

## Add a user-guide page

1. Write the page as Markdown in `docs/user/en/<slug>.md`, with the same front matter
   (`title`, `slug`, `category`) as the existing pages.
2. Add the slug to `docs/user/en/_nav.yml`; a test fails if a page is missing from it.
3. If a metric should link to the page, point its key at `<slug>#<heading-id>` in
   `src/vocal_analyzer/web/docs_registry.py`. Every metric key needs an entry there.
4. Run `make docs`. The output, `src/vocal_analyzer/web/docs/en/`, is generated and
   gitignored; never edit it.

User-facing wording rules are in `docs/user/STYLE.md`.

## Where things live

| Need | Start here |
| --- | --- |
| System design, invariants, change impact | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) |
| HTTP API contract | [docs/api/README.md](docs/api/README.md) and the committed `docs/api/openapi.json` |
| Evidence for each metric | [docs/validation.md](docs/validation.md) |
| Benchmark harness and baselines | [BENCHMARKS.md](BENCHMARKS.md) |
| Design decisions | `docs/design/` |
| CLI commands and renderers | `src/vocal_analyzer/cli/` |
| Acoustic computation | `src/vocal_analyzer/engine/` |
| Result shape, ranges and profiles | `src/vocal_analyzer/models/` |
| Metric display registry and summaries | `src/vocal_analyzer/summaries/` |
| FastAPI routers | `src/vocal_analyzer/web/` |
| Live preview engine | `src/vocal_analyzer/realtime/` |
| Browser worker, storage and packages | `web/app/worker/`, `web/app/storage/`, `web/app/packages/` |
| Tests | the matching `tests/test_*` directory; `tests/e2e/` for Playwright |

## Conventions

- Use Makefile targets or `uv run`; never bare `python` or `pytest`.
- Commits are conventional (`type(scope): subject`) and atomic, one logical change each.
- Open pull requests as drafts and mark one ready only when it should merge; the pull
  request template asks which user-guide page and *What's new* entry you updated.
- User-facing wording describes; it never diagnoses or prescribes.
