# vocal-analyzer — Agent Guide

`CLAUDE.md` imports this file via `@AGENTS.md`; edit this file, never `CLAUDE.md`.
Maintain code quality and structural coherence across the repository; prefer reusing and
simplifying existing abstractions over adding parallel code paths. Where this guide disagrees
with the source code, follow the source code and fix this file.

Documentation layout and writing standards live in `docs/README.md`; contributor setup,
workflow tables, and size limits live in `CONTRIBUTING.md`.

## Running and verifying

- Run `Makefile` targets rather than the raw commands they wrap (`make help` lists them).
  - `make sync` and `make web-install`: full local setup. Never run a partial
    `uv sync --extra web`, which silently removes `transcribe` and `neural`.
  - `make verify`: run before every push (hooks check, `make static`, `.venv-ci` test
    collection with PR dependencies, and diff-selected tests since `BASE_REF`, default
    `origin/main`). The `pre-push` hook runs `make static`.
  - `make test TEST_PATHS=...`: run targeted tests covering your change.
  - `make ci`: reproduces CI's `lint-and-test` locally when diagnosing a CI failure; do not
    run it routinely before pushes.
  - `make web-build`: builds the Vite bundle and stylesheets from `web/ui-src/` (gitignored).
  - `make check-exercise-migration`: checks remaining Python Practice rule callers moving to
    Rust (run by `make fitness` and `make metrics-ratchet`).
- **Science-only diffs:** When every changed path since `BASE_REF` matches `SCIENCE_PATHS`
  and none is TypeScript, as checked in `scripts/ci_changes.py`, PR CI skips
  `web-test` and `frontend`-marked tests, and
  `make static` skips `web-typecheck`. Every node test in `tests/test_web` is marked
  `frontend` unless marked `live_python`; mark node tests that check `web/app` against live
  Python output as `live_python` so science-only diffs still run them.
- **PR vs. nightly dependencies:** PR CI installs only `dev` and `docs` (checked locally by
  `make verify` in `.venv-ci`). Nightly and manual CI also install `validation-comparators`
  on Python 3.11, `anchors` (`klattwerk`) on 3.11 `main`, and `web`, `transcribe`, and
  `neural` on Python 3.14.
- **Data isolation:** `pytest` isolates its own data directories. Any other process (script,
  ad-hoc server, subagent) must set `VOCAL_ANALYZER_DATA_DIR` and `VOCAL_ANALYZER_CONFIG_DIR`
  to temporary directories. Tests never touch a personal instance
  (`docs/deploy/personal-server.md`).
- **Benchmarks:** Full benchmark suites take several minutes; run them in the background and
  resume on completion. In a new worktree, run `make bench-cache-link` first to reuse
  corpora cached under `~/.cache/vocal-analyzer/benchmarks`.

## Pull requests and CI

- Open PRs as **drafts**, push after `make verify` passes, and mark a PR ready only when it
  should merge. Drafts run gate, metrics, and docs jobs (`Draft checks`); marking ready runs
  the test jobs, Benchmark Smoke, and the required `CI success` check. In a stack of PRs,
  mark only the integration PR ready.
- Merge with `gh pr merge --auto --merge` (merge commit when `CI success` passes; never
  squash or rebase). Use atomic conventional commits (`type(scope): subject`).
- **Runners:** Fork PRs run on GitHub-hosted `ubuntu-24.04` (maintainer approves first run).
  Same-repo PRs, manual runs, and schedules use `CI_RUNNER` (Linux x86_64), `CI_RUNNER_LIGHT`
  (sub-minute jobs), and `CI_RUNNER_MAC` (`lint-and-test` and `browser-e2e` on same-repo
  PRs, falling back to `CI_RUNNER`). Dependabot PRs and `dependabot/` manual runs always use
  Linux runners, never `CI_RUNNER_MAC`.
- **Nightly and budgets:** PRs test Python 3.11 and Chromium; nightly `main` adds coverage,
  Python 3.12–3.14, Firefox, WebKit, and `klattwerk` anchors (reporting failures to
  "Nightly CI failed on main"). CPU-heavy steps run via `scripts/ci_heavy.sh`. Job time
  budgets (`[ci_budget.jobs."ci.yml"]`) and wait caps (`[ci_budget.slot_wait_p95]`) live in
  `.repo-gates.toml` (audited daily into "CI over budget"). Lower budgets with
  `repo-gates ci-audit --workflow ci.yml --update` (no label needed); raising a budget
  requires `ratchet-loosen`.
- **Approved browser releases:** When the maintainer has approved the exact main commit,
  preview, production promotion and GitHub publication, run `make browser-release-publish`
  once with the inputs in `docs/deploy/browser-site.md`. Keep the stages in one job and
  report its final status. Use the separate preview command for preview-only approval.
- **Manual workflow checks:** Run a workflow outside PR CI manually on your PR branch at
  most twice per change—never on `main`, never for publish/deploy/storage workflows, and
  never selecting GitHub-hosted runners. Never commit temporary diagnostic workflows.
- **Ratchets:** Code-health metrics in `.repo-gates.toml` and `scripts/metrics-baseline.json`
  ratchet downward only (no dates). Lower `practice.python_migration_sites` and delete
  allowlist rows when migrating callers (`uv run python scripts/migrate_exercise_callers.py FILE ...`).
  Loosening any gate (baseline metric, file-size ceiling, `.gitattributes` class, or
  repo-gates pin) fails CI unless the maintainer applies `ratchet-loosen` after reviewing
  the PR body's justification, followed by a push.

## Public text

- Commits, PR/issue titles and bodies, comments, and tracked files are public. Never include
  local file paths, private note links, local session IDs, transcript paths, hostnames, or
  values measured from the maintainer's own recordings (`Claude-Session:` trailers from
  Claude Code on the web may stay). Keep private evidence outside the repo; describe results
  in words or reproduce them with public fixtures.
- Code comments, docstrings, user-visible strings, and docs explain the reason in place and
  cite **no issue or PR numbers** (put those in commit messages and PR bodies).
- `repo-gates public-text` enforces these patterns in pre-commit, `commit-msg`, `make public-text`,
  and the `Public text` workflow (plus any local `REPO_GATES_PRIVATE_TERMS` file). Check PR
  or issue bodies before posting with
  `uvx --from git+https://github.com/sophieships/repo-gates@<sha> repo-gates public-text --file body.md`,
  using `version` from `.repo-gates.toml`. Allowlisting a synthetic placeholder under
  `[public_text] allow` requires `ratchet-loosen`; never allowlist real private data.

## Core invariants

- **Whole-recording formants are the continuity baseline** for history, benchmarks, and
  comparisons. Per-vowel formants are additive and never replace whole-recording metrics.
- **Canonical defaults and Resonance (F1–F3):** Each metric family has one canonical default
  (`docs/design/presentation-policy.md`). Resonance's canonical default is whole-recording
  formant dispersion in Hz (D4) across headlines, history, benchmarks, and Compare; apparent
  tract length (cm) is a display unit, never a 0–100 score. F1–F3 spacing, `(F3 − F1) / 2`,
  is a second user-facing number named `"Resonance (F1–F3)"` on every surface that shows it
  (live gauge, timeline, Compare lane, saved-take card), follows the resonance unit setting,
  and is never shown with a band or score. `rust/crates/vocal-core/src/presentation/timeline.rs`
  is the single implementation over stored formant tracks.
- **Classification visibility:** Web payloads carry classification and reference ranges, but
  no web surface draws them until the help sheet does. The CLI applies `show_classification`
  to its own output.
- **Configuration split:** Scalar settings live in `config.toml`; structured web preferences
  live in `preferences.json` behind `/api/v1/preferences` with catalog-validated layouts.
- **DOM safety:** Frontend code builds DOM strictly with `createElement`, `textContent`, and
  `setAttribute` (no raw-HTML setters such as `innerHTML`), because rendered text includes
  user labels and transcripts.
- **Adapter parity:** Every change to `ApplicationOperations` ships in both installed and
  browser adapters, or the browser adapter throws `CAPABILITY_UNAVAILABLE` and the PR body
  names the gap and its issue.
- **Migrations:** Start a migration only with (1) a lint rule rejecting the old form in new
  or changed code, (2) a downward-only baseline or allowlist count, and (3) a codemod or
  tracker target. Lower the baseline in the same commit that removes sites.
- **UI redesign spec:** `docs/design/redesign/` leads shipped surfaces; amend the spec in
  the same PR that changes behavior. Where private Figma files and the spec disagree, the
  spec is authoritative.

## Issues and domain conventions

- Follow `docs/agents/domain.md` (read `GLOSSARY.md` and `docs/adr/` before exploring),
  `docs/agents/issue-tracker.md` (`gh` conventions), and `docs/agents/triage-labels.md`
  (`ready-for-agent` for fully specified tickets; `needs-decision` for tickets awaiting the
  maintainer).
