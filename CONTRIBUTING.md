# Contributing

This file is the setup and verification guide for human contributors and coding agents.
Agent operating rules live in [`AGENTS.md`](AGENTS.md) (`CLAUDE.md` imports it);
documentation layout and writing standards live in [`docs/README.md`](docs/README.md);
`make help` lists every Makefile target.

`old PR 123` and `old issue 123` in commit messages refer to the private tracker that
preceded publication.

## Prerequisites

- Python 3.11 or later (`requires-python` in `pyproject.toml`)
- [uv](https://docs.astral.sh/uv/)
- The Rust toolchain `rust/rust-toolchain.toml` pins, and a C compiler for linking it:
  every `uv sync` builds the live analyzer's binding (`rust/crates/vocal-core-py`) with it.
  Install [rustup](https://rustup.rs/), then the pinned toolchain with
  `cd rust && ~/.cargo/bin/rustup toolchain install`. Make targets find cargo in
  `$CARGO_HOME/bin` (default `~/.cargo/bin`).
- Node.js 24 and npm (the front-end build, TypeScript checks, node tests and DOM goldens)
- ffmpeg, for the benchmark codec controls (`benchmarks/controls.py`), `make bench-smoke`
  and `make bench-repeatability`; the unit tests mock it
- jq, for `make bench-compare` and the targets built on it (`bench-smoke`, `bench-gold`,
  `bench-robustness`, `bench-corridor`)
- Playwright browsers, for the end-to-end tests: `make web-e2e-install`
- shellcheck, if you change `scripts/*.sh` (CI runs it)
- Docker with Compose, only for the Compose targets (`make up`, `make logs`, `make down` and the
  others beside them in the Makefile) and the packaged-docs check

## Set up

```bash
make sync          # uv sync with the web, transcribe and neural extras and the docs group;
                   # builds the Rust binding, and rebuilds it whenever rust/ changes
make web-install   # npm ci for the front-end toolchain
make hooks         # once per clone: enable .githooks/
```

Never run `uv sync --extra <one>` on its own: uv removes every extra you do not name, so
transcription and speaker similarity stop working. `uv run vocal-analyzer doctor`
reports which optional capabilities are installed.

The pre-commit hook rebuilds the user guide when its sources change, checks the OpenAPI
artifact when API sources change, runs Ruff when Python, workflow, `pyproject.toml` or
`Makefile` files change, and applies the file-size cap and the public-text check to staged
files; the `commit-msg` hook applies the public-text check to the message. Ruff checks lint and
formatting; `make format` formats `src/`, `tests/` and `benchmarks/`. Biome formats JavaScript
and TypeScript: `make web-format` applies it and `make web-format-check` checks it. A branch
started before a formatting commit (listed in `.git-blame-ignore-revs`) catches up with
`scripts/reformat-branch`, which merges main and formats the branch's own changes the same way.

Any process other than pytest that must not touch your own recordings (a script, an
ad-hoc server, an agent) needs `VOCAL_ANALYZER_DATA_DIR` and `VOCAL_ANALYZER_CONFIG_DIR`
pointed at a temporary directory; pytest isolates itself.

## Checks before a pull request

```text
make static  gates (guard, file-size cap, public text, PR size against BASE_REF), Ruff, mypy, import-contract
             fitness, contract check, and tsc unless every changed path is science-only. The
             pre-push hook runs it.
make verify  check-hooks, make static, a collection of the suite with CI's dependency set, and
             the test files changed since BASE_REF. Run it before a push.
make ci      Ruff, mypy, import-contract fitness, tsc, the CSS and Vite build, node tests, contract
             check, baseline audit, OpenAPI check, and pytest in parallel without the performance
             tests.
GitHub CI    runs shellcheck on every pull request; on a ready pull-request head it runs the
             suite, Playwright e2e (make web-e2e) and the Docker packaged-docs check when the
             changed paths call for each. `CI success` is the gate.
```

Run `make verify` before every push, and the tests that cover your change with
`make test TEST_PATHS=...`. `make ci` reproduces a CI failure locally; run it when you
change `.github/`, the Makefile's CI targets, the OpenAPI schema or baselines. Two realtime performance tests are
timing-sensitive and can fail under parallel load; rerun a failure alone before treating it
as a regression. A test that runs for 300 seconds fails and prints every thread's stack. If
it still cannot stop, its process ends at 360 seconds. Both limits are in `pyproject.toml`.

| Workflow | Local equivalent |
| --- | --- |
| `ci.yml` | `make ci` (the `lint-and-test` job), plus `make web-e2e` (`browser-e2e`); `make test-coverage` for the scheduled 3.11 leg. The gates, docs, shell, packaging and Rust jobs have no single local target |
| `benchmark-smoke.yml` (pull requests, skipped on drafts) | `make bench-smoke` |
| `transcription-smoke.yml` | `make transcription-smoke` |
| `benchmark-baselines.yml` (weekly) | `make bench-gold`, `make bench-robustness`, `make bench-compare SUITE=sustained-vowel`, `make bench-corridor` |
| `pvqd-pilot-baseline.yml` (weekly, manual) | `make bench-compare SUITE=pvqd-pilot`; the workflow also checks that an injected pitch change fails the comparison |
| `browser-runtime.yml`, `browser-pages.yml` | [docs/deploy/browser-pages-release.md](docs/deploy/browser-pages-release.md) |
| `dependency-audit.yml` (weekly) | `make audit-deps`, `make audit-web-deps`, `cargo audit --no-yanked --file rust/Cargo.lock` with cargo-audit 0.23.0 |
| `public-text.yml` (pull requests, also when the title or body is edited) | `make public-text` for the commits |

If the RustSec fetch fails, retry after the database is available. For a reported
advisory, review the affected dependency and update it in a separate change.
Run `make rust-check rust-wasm-check rust-parity` and review any change to the WebAssembly pin.

Run `VOCAL_REQUIRE_RUST_CORE=1 make test TEST_PATHS=tests/test_rust_core` to
check the shipped module. Set `VOCAL_CORE_WASM` to test a specific file.
`make rust-parity` always tests a fresh build.

`make rust-check` denies warnings across native libraries, tests and examples.
Production libraries also run stricter Clippy checks on native and WebAssembly
builds. Use checked access for slices and propagate errors from fallible operations.
Document public errors, panic conditions and safety requirements. Explain why each
unsafe block is sound. See `RUST_LIB_LINTS` in `rust/rust.mk` for the enforced list.

Every job for a fork pull request runs on GitHub-hosted `ubuntu-24.04`.
A maintainer approves the first workflow run of each new contributor. Same-repository
pull requests, manual runs and scheduled jobs use the runners that the repository
variables name: `CI_RUNNER` for Linux x86_64, `CI_RUNNER_LIGHT` for sub-minute jobs and
`CI_RUNNER_MAC` for `lint-and-test` and `browser-e2e` on same-repository pull requests.
The last two fall back to `CI_RUNNER` when unset or when `CI_RUNNER` is `ubuntu-latest`. Dependabot pull requests and manual
dispatches on `dependabot/` branches use the Linux runners, never `CI_RUNNER_MAC`.

### If you changed X, also run Y

| Change | Focused check |
| --- | --- |
| Engine or model logic | Matching `tests/test_engine/*` or `tests/test_models/*`; see [Metric changes](#metric-changes) |
| CLI command or renderer | Matching `tests/test_cli/*` |
| Web API or DTOs | Matching `tests/test_web/*`; `make openapi` and commit `docs/api/openapi.json` |
| Web UI (`web/app/`, `index.html`) | Follow `.claude/skills/web-dom-tests/SKILL.md`; look at it in `make dev-serve` |
| CSS (`web/ui-src/`) | `make web-build`, or `make web-dev` for live updates |
| User guide | `make docs` and `uv run pytest tests/test_docs_content.py` |
| Benchmarks, tolerances or baselines | Targeted `tests/test_benchmarks/*` and [BENCHMARKS.md](BENCHMARKS.md); a full suite takes minutes, so run it in the background |
| Makefile, hooks or scripts | `make help`, `bash -n .githooks/pre-commit`, `shellcheck scripts/*.sh` |

Branch coverage runs on the Python 3.11 leg of the nightly and manual `ci.yml` runs;
pull requests skip it. The `codecov` job then uploads the report to Codecov with GitHub's
OIDC token, so the repository stores no Codecov secret. Run `make test-coverage` locally
when a change adds or removes branches. It and the scheduled leg share `fail_under` in
`pyproject.toml`, which applies to `src/vocal_analyzer`; both also print the coverage of
`benchmarks/`, which has no floor. When coverage of `src/vocal_analyzer` rises by a whole
point, raise the floor in the same pull request; never lower it to admit untested code.

## Size limits

`make gates` and the `repo-gates` CI job run [repo-gates](https://github.com/sophieships/repo-gates)
at the commit `.repo-gates.toml` pins:

- **Pull request size.** It counts new production lines; moved lines, tests, docs,
  fixtures and generated files are counted separately and not limited. Over 600 new lines
  it asks whether part of the change could land first; over 1,200 it fails unless a
  maintainer approves the size. Split a large change into pull requests that each stand
  on their own; do not shrink code to fit.
- **File size.** A changed file over 20,000 bytes fails unless `.repo-gates.toml` gives
  it an allowance or a ceiling, and a file already over the cap may not grow. Split the
  file at a seam.
- **Architecture metrics.** `make metrics-ratchet` fails when a metric in
  `scripts/metrics-baseline.json` (import cycles, duplicated code, unused code, files over
  the cap, mutation scores) gets worse.
- **Practice migration.** `make check-exercise-migration` rejects new callers of the Python
  rules moving to Rust. Delete the corresponding allowlist rows and lower the metric when
  you move callers.

A pull request that loosens one of these limits says what it loosens and why, and a
maintainer labels it `ratchet-loosen` after reading the diff.

## Metric changes

Any change that can move a measured number (`src/vocal_analyzer/engine/`, `models/`,
`summaries/`, benchmark tolerances or baselines) follows the checklist in
`.claude/skills/metric-change/SKILL.md`. It needs a record in the same pull request:

- a method-version bump in `src/vocal_analyzer/engine/method_versions.py` and its
  explanation in [docs/design/measurement-methods.md](docs/design/measurement-methods.md)
  when stored numbers change meaning;
- an entry in [docs/validation-method-changes.md](docs/validation-method-changes.md)
  when the change moves a metric's evidence;
- for a new baseline, a delta report under `benchmarks/baselines/deltas/` and the pull
  request contents listed in [BENCHMARKS.md](BENCHMARKS.md#benchmark-pull-requests).

Labels, display units, serialization shape and refactors that keep an estimator's output
need no record.

## Front-end development

The UI is strict TypeScript in `web/app/`, built by Vite (`vite.config.ts`) from the page
shell `src/vocal_analyzer/web/static/index.html` into `src/vocal_analyzer/web/build/`,
which FastAPI serves. Studio code is in `web/app/studio/`. Vite bundles the component
stylesheets from `web/ui-src/input.css` into the build directory.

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

`prototypes/` holds pre-redesign (June 2026) static HTML mock-ups kept for reference only;
nothing builds, serves, or tests them. Current UI specifications live in
[`docs/design/redesign/`](docs/design/redesign/README.md) and
[`docs/design/design-system.md`](docs/design/design-system.md).

## Change the user guide

Most changes to the app need no change to the guide. Read [docs/user/STYLE.md](docs/user/STYLE.md)
first: the guide has a capped word count, and it says what earns a sentence.

1. Edit the page in `docs/user/en/<slug>.md`. A new or removed page also changes
   `docs/user/en/_nav.yml`.
2. A measurement with an Explain button points at `<slug>#<heading-id>` in
   `src/vocal_analyzer/web/docs_registry.py`.
3. Run `make docs`. The output, `src/vocal_analyzer/web/docs/en/`, is generated and
   gitignored; never edit it.
4. If the guide got shorter, commit the edit and run `make metrics-baseline` to lower the cap.

## Where things live

| Need | Start here |
| --- | --- |
| Documentation index and writing standard | [docs/README.md](docs/README.md) |
| System design, invariants, change impact | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) |
| Terms and recorded decisions | [GLOSSARY.md](GLOSSARY.md) and [docs/adr/](docs/adr/) |
| HTTP API contract | [docs/api/README.md](docs/api/README.md) and the committed `docs/api/openapi.json` |
| Evidence for each metric | [docs/validation.md](docs/validation.md) |
| Full references for sources the code cites | [docs/science/references.md](docs/science/references.md), then [docs/user/en/sources.md](docs/user/en/sources.md) |
| Benchmark harness and baselines | [BENCHMARKS.md](BENCHMARKS.md) |
| Design decisions | `docs/design/` |
| CLI commands and renderers | `src/vocal_analyzer/cli/` |
| Acoustic computation | `src/vocal_analyzer/engine/` |
| Live estimators (Rust) | `rust/crates/` |
| Result shape, ranges and profiles | `src/vocal_analyzer/models/` |
| Metric display registry and summaries | `src/vocal_analyzer/summaries/` |
| FastAPI routers | `src/vocal_analyzer/web/` |
| Live preview engine | `src/vocal_analyzer/realtime/` |
| Browser worker, storage and packages | `web/app/worker/`, `web/app/storage/`, `web/app/packages/` |
| Tests | the matching `tests/test_*` directory; `tests/e2e/` for Playwright |

## Commits and pull requests

- Use Makefile targets or `uv run`; never bare `python` or `pytest`.
- Commits are conventional (`type(scope): subject`, for example
  `fix(engine): skip unvoiced frames in CPPS`) and atomic, one logical change each.
- Open pull requests as drafts and mark one ready only when it should merge; marking it
  ready starts the test jobs its changed paths call for. Pull requests merge with a merge commit, never squash
  or rebase.
- The pull request body says what changed and why, which checks you ran, and, for a
  change users see, any user-guide page you updated. The template asks for these.
- User-facing wording describes; it never diagnoses or prescribes.
- Code comments, docstrings, user-visible strings and docs say the reason where the code
  or text is and cite no issue or pull request numbers; those numbers belong in commit
  messages and pull request bodies.
- Contributions are accepted under this repository's MIT license.

## Public text

Commit messages, pull requests, issues and committed files are public, so they carry no
local paths, host names, private links, session identifiers or measurements from anyone's
own recordings. Evidence that needs those stays on your machine; describe the result in
words or with a public fixture. `repo-gates public-text` checks staged lines and commit
messages in the hooks, the branch's commits in `make public-text`, and a pull request's
commits, title and body in the `Public text` workflow. Locally it also checks your own
private terms when the private-terms file the repo-gates README describes exists.

Report security problems privately, as [SECURITY.md](SECURITY.md) describes, and follow
the [code of conduct](CODE_OF_CONDUCT.md).
