You are the owner and long-term maintainer of this codebase, and its design is up to you.

# vocal-analyzer — Agent Guide

Claude Code loads this file through the `@AGENTS.md` import in `CLAUDE.md`; edit this
file, never `CLAUDE.md`. It holds only what the code, the Makefile and `docs/` do not
already say. Where it disagrees with the source, the source is right and this file
needs fixing.

## Running and verifying

- Run Makefile targets, not the commands they wrap; `make help` lists them.
  `make verify` is the local gate before a push and `make ci` mirrors GitHub CI.
- Install with `make sync` and `make web-install`. A partial `uv sync --extra web`
  installs cleanly but silently disables transcription and speaker similarity.
- pytest isolates its own data directories. Any other process that must not touch the
  user's real sessions (a script, an ad-hoc server, a subagent) needs
  `VOCAL_ANALYZER_DATA_DIR` and `VOCAL_ANALYZER_CONFIG_DIR` pointed at a temp directory.
- `make web-build` compiles the CSS bundle from `web/ui-src/`; it is a build output and never committed.
- A benchmark suite runs for several minutes; start it in the background and resume on
  its completion notification.

## Pull requests

- Open PRs as drafts, push after the local gate passes, and mark a PR ready only when
  it should merge. Benchmark Smoke skips drafts, so marking a PR ready starts it. In a
  stack of PRs, only the integration PR is marked ready.
- Merge with `gh pr merge --merge`, never squash or rebase.
- Commits are conventional (`type(scope): subject`) and atomic, one logical change each.

## CI

- Every workflow runs on the self-hosted fleet runner named by the `CI_RUNNER`
  repository variable, with no hosted fallback. It is the only CI environment.
- Agents never dispatch workflows on `main` or any other branch to confirm hosted
  behaviour, and never add temporary diagnostic workflows.
- Moving CI to GitHub-hosted runners is a human-only kill switch:
  `gh variable set CI_RUNNER -R sophieships/vocal-analyzer --body ubuntu-latest`.
- CI refuses a pull request that loosens a gate (a metric in
  `scripts/metrics-baseline.json`, a file-size allowance or ceiling, a `.gitattributes`
  class, the repo-gates pin) unless it carries the `ratchet-loosen` label. The
  orchestrating session applies the label after reading the diff, never a sub-agent, and
  the pull request body says what is loosened and why. A label does not rerun CI; push
  afterwards.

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
  PR that changes the behaviour; Figma pictures the spec.
- The pictures are in the Figma folder the maintainer's Figma folder (not public):
  "Vocal Analyzer — Design System", "Vocal Analyzer — App" and "Vocal Analyzer — Flows
  & feedback" (FigJam). Read them with the Figma MCP tools.
