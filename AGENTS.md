You are the owner and long-term maintainer of this codebase, and its design is up to you.

# vocal-analyzer — Agent Guide

Claude Code loads this file through the `@AGENTS.md` import in `CLAUDE.md`; edit this
file, never `CLAUDE.md`. It holds only what the code, the Makefile and `docs/` do not
already say. Where it disagrees with the source, the source is right and this file
needs fixing.

## Running and verifying

- Run Makefile targets, not the commands they wrap; `make help` lists them.
  The test suite runs once per ready head, in CI; `CI success` is the gate. Before a
  push run `make verify`: the static checks, a collection of the suite and the test files
  the diff since `BASE_REF` (default `origin/main`) changes. Run the tests that cover
  your change with `make test TEST_PATHS=...`. `make ci` runs what CI's `lint-and-test`
  runs; use it to diagnose a CI failure, never as a step before each push. The
  `pre-push` hook runs `make static`.
- When every path changed since `BASE_REF` is in `SCIENCE_PATHS` in
  `scripts/ci_changes.py`, the PR's CI leaves out `web-test` and the tests marked
  `frontend`, and `make static` leaves out `web-typecheck`.
- Every node test in `tests/test_web` is marked `frontend` unless it is marked
  `live_python`: a node test that checks web/app against Python output computed during the
  test needs that marker, or science-only diffs skip it.
- CI's test job installs `dev` and `docs` only, no extras and no `anchors`. `make verify`
  collects the suite in `.venv-ci` with that set, so a test module that imports a package
  only an extra brings fails locally too.
- Install with `make sync` and `make web-install`. A partial `uv sync --extra web`
  installs cleanly but silently disables transcription and speaker similarity.
- pytest isolates its own data directories. Any other process that must not touch the
  user's real sessions (a script, an ad-hoc server, a subagent) needs
  `VOCAL_ANALYZER_DATA_DIR` and `VOCAL_ANALYZER_CONFIG_DIR` pointed at a temp directory.
- `make web-build` compiles the CSS bundle from `web/ui-src/`; it is a build output and never committed.
- A benchmark suite runs for several minutes; start it in the background and resume on
  its completion notification.

## Pull requests

- Open PRs as drafts, push after `make verify` passes, and mark a PR ready only when
  it should merge. A draft runs only the gate, metrics and docs jobs and reports them as
  `Draft checks`. Marking the PR ready starts the test jobs, Benchmark Smoke and the
  required `CI success` check. In a stack of PRs, only the integration PR is marked ready.
- Merge with `gh pr merge --auto --merge`, which merges when `CI success` passes; never
  squash or rebase.
- Commits are conventional (`type(scope): subject`) and atomic, one logical change each.

## CI

- Every workflow runs on self-hosted runners, with no hosted fallback. Three repository
  variables route the jobs: `CI_RUNNER` names the Linux x86_64 runners on the runner host,
  `CI_RUNNER_LIGHT` the runner there kept for sub-minute jobs, and `CI_RUNNER_MAC` the
  arm64 runners on Sophie's Mac, which run a pull request's `lint-and-test` and
  `browser-e2e`. With `CI_RUNNER_LIGHT` or `CI_RUNNER_MAC` deleted, its jobs run on
  `CI_RUNNER`.
- A pull request tests Python 3.11 and Chromium. The nightly run of `main` on Linux adds
  coverage, Python 3.12 and 3.13, Firefox and WebKit, and reports a failure in the open
  issue "Nightly CI failed on main".
- A CPU-heavy step starts through `scripts/ci_heavy.sh`. On the runner host it waits for
  one of the host's two heavy-job slots, which the other repositories' runners share.
- Each CI job has a time budget in seconds in `.repo-gates.toml`
  (`[ci_budget.jobs."ci.yml"]`). The weekly `CI time audit` workflow compares it with
  the job's median over the last 150 pull-request runs and reports a job over budget in
  the open issue "CI over budget". Fix the job that got slower. Raising a budget needs
  `ratchet-loosen`; `repo-gates ci-audit --workflow ci.yml --update` lowers budgets to
  1.25 times the current medians and needs no label.
- Agents never dispatch workflows on `main` or any other branch to confirm hosted
  behavior, and never add temporary diagnostic workflows.
- Moving CI to GitHub-hosted runners is a human-only kill switch:
  `gh variable set CI_RUNNER -R sophieships/vocal-analyzer --body ubuntu-latest`.
- CI refuses a pull request that loosens a gate (a metric in
  `scripts/metrics-baseline.json`, a file-size allowance or ceiling, a `.gitattributes`
  class, the repo-gates pin) unless it carries the `ratchet-loosen` label. The
  orchestrating session applies the label after reading the diff, never a sub-agent, and
  the pull request body says what is loosened and why. A label does not rerun CI; push
  afterward.

## Sophie's instance

- Her app runs a pinned commit of `main` from the two-slot checkout in
  `docs/deploy/personal-server.md`.
- Agents deploy it with `make service-deploy` after a wave's PRs merge and when she
  asks, never after each merge, and report the deployed commit.
- Tests never write to that instance; they run their own server and data directory.

## Agent skills

- Issues are GitHub Issues in this repo; `docs/agents/issue-tracker.md` has the `gh` conventions.
- `ready-for-agent` marks a fully specified ticket; `needs-decision` marks one waiting on Sophie
  (`docs/agents/triage-labels.md`).
- Read `GLOSSARY.md` and `docs/adr/` before exploring; `docs/agents/domain.md` has the rules.

## Invariants

- Whole-recording formants are the continuity baseline for history, benchmarks and
  comparisons, so older sessions stay comparable. Per-vowel formants add to them and
  never replace them.
- Each metric family has one canonical default field, and every surface shows it
  (`docs/design/presentation-policy.md`). Resonance is formant dispersion in Hz;
  vocal-tract length in cm is a display unit, never a 0–100 score.
- Web payloads carry the classification and the reference ranges; no web surface draws
  them until the help sheet does. The CLI applies `show_classification` to its own output.
- Scalar settings live in `config.toml`; structured web preferences live in
  `preferences.json` behind `/api/v1/preferences`, and layouts are validated against
  the UI catalog.
- Frontend code builds DOM with `createElement`, `textContent` and `setAttribute`
  because rendered strings include user labels and transcripts. Raw-HTML setters such
  as `innerHTML` are not used.
- A change to `ApplicationOperations` ships in both adapters, or the browser adapter
  throws `CAPABILITY_UNAVAILABLE` for it and the PR body names the gap and its issue.

## Design

- The redesign spec in `docs/design/redesign/` describes UI that ships surface by
  surface; for those surfaces the spec leads and the code follows. Amend the spec in the
  PR that changes the behavior; Figma pictures the spec.
- The pictures are in the Figma folder the maintainer's Figma folder (not public):
  "Vocal Analyzer — Design System", "Vocal Analyzer — App" and "Vocal Analyzer — Flows
  & feedback" (FigJam). Read them with the Figma MCP tools.
