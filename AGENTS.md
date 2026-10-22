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
- The CSS bundle is committed. After editing `web/ui-src/`, run `make css` and commit
  the rebuilt bundle.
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
- Gender coding is a display preference applied in the browser. Web payloads always
  carry the classification; the CLI applies `show_classification` to its own output.
- Scalar settings live in `config.toml`; structured web preferences live in
  `preferences.json` behind `/api/v1/preferences`, and layouts are validated against
  the UI catalog.
- Frontend code builds DOM with `createElement`, `textContent` and `setAttribute`
  because rendered strings include user labels and transcripts. Raw-HTML setters such
  as `innerHTML` are not used.

## Design

- Designs live in the Figma folder the maintainer's Figma folder (not public):
  "Vocal Analyzer — Design System" (variables, styles and components, with CSS names in
  each variable's code syntax and each component's description), "Vocal Analyzer — App"
  (screens, one page per surface) and "Vocal Analyzer — Flows & feedback" (FigJam).
  Use the Figma MCP tools to read them. They hold the redesign, which the code does not
  implement yet, so the shipped UI and Figma are expected to differ.
