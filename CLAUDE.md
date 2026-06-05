Use `uv`, not bare `python`/`pytest`; canonical verification is `uv run pytest -q` and `uv run ruff check src tests benchmarks`.
Run the web UI with `make up` (docker compose, all extras baked in) or `make sync && make dev-serve` locally — plain `uv sync --extra web` silently skips whisper transcription and WeSpeaker similarity.
The `Makefile` lists every canonical run command; prefer it (or the `uv run ...` form it wraps) over ad-hoc invocations.
`CLAUDE.md` is the source of truth for agent guidance; keep `AGENTS.md` synced with `scripts/sync_agents.sh` or the repo hook (`git config core.hooksPath .githooks`).
Commit style here is small and scoped: `fix(...)`, `test(...)`, `docs(...)`, `feat(...)`.
When both formant modes exist, whole-recording stays the continuity baseline for history/benchmarks/comparisons; per-vowel is additive.
Benchmark normalization intentionally strips raw `vowel_segments`/`vowel_summaries` and compares aggregate metrics only.
When merging PRs, always use `gh pr merge --merge` (merge commit, not squash or rebase).
Benchmark suites (`uv run python -m benchmarks.run`) take 5-10 min; run with `run_in_background` and wait for the completion notification — never poll in a loop.
The web UI is a buildless vanilla-JS redesign across four hash-routed surfaces — Home (`#home`), Analyze/Studio (`#analyze`), Practice (`#practice`), Settings (`#settings`) — with Home driven by a block registry (`descriptors.js`); the legacy Analyze dashboard shell still uses `app.css`/`summary.js` and is migrated (and cleaned up) last.
Styling is Tailwind v4 compiled to a committed bundle (`src/vocal_analyzer/web/static/dist/app.css`); after editing `web/ui-src/input.css` or `tokens.css`, run `make css` and commit the rebuilt bundle. Tokens, theming, components, and fonts are documented in `docs/design/design-system.md`.
Each metric family declares one canonical default field in the registry (resonance = formant dispersion in Hz; VTL cm is a derived display unit, never a 0–100 score); every surface renders that default and customization is per-surface and additive (INTEGRATION-PLAN §4).
Web prefs split by concern: `config.toml` (`cli/config.py`) holds scalars (`goal_profile`, `show_classification`, whisper); `preferences.json` (`web/preferences.py`) holds structured prefs (`target_overrides`, per-surface `layout`, `display`) via GET/PATCH `/api/v1/preferences`, with layouts catalog-validated (`ui_catalog.py validate_layout`) against GET `/api/v1/ui/catalog`.
Build DOM with `createElement`/`textContent`/`setAttribute`, never raw-HTML setters (a PreToolUse hook blocks `innerHTML`-style assignments); pure UI logic goes in window-attached IIFE modules (e.g. `descriptors.js`, `*-logic.js`) that are node-tested without a DOM.
