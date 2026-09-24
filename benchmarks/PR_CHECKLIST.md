# Benchmark PR Checklist

Use this checklist when opening or reviewing benchmark-related pull requests.

## PR Summary

- Explain the regression risk being addressed.
- List the issues closed by the PR.
- List the issues intentionally deferred.
- Call out any changes to corpus membership, tolerances, or baseline bundles.

## Commands Run

- Hosted benchmark smoke (automatic on PR): `uv run python -m benchmarks.run --suite public-seed --subset smoke --json`
- Hosted smoke compare (automatic on PR): `uv run python -m benchmarks.compare against-baseline <run_dir> <registry-baseline> --subset smoke --exit-nonzero-on-fail`
- Registry-backed local compare: `make bench-compare SUITE=<suite> BENCH_SUBSET=<all|smoke>`
- Corridor-on legs re-run? When a change can move formant-ceiling selection,
  run `make bench-compare SUITE=<suite> CORRIDOR=on` for every suite with a
  `<suite>:corridor-on` registry key (`make bench-corridor` for sustained-vowel).
- Registry-pinned baseline bundle audit: `make bench-audit`
- Gold-standard validation compare: `make bench-gold`
- PVQD rated-cohort materialization/run when PVQD membership changes:
  `uv run python -m benchmarks.download --suite pvqd-pilot` and
  `uv run python -m benchmarks.run --suite pvqd-pilot --json`
- PVQD perception model report when model artifacts change:
  `uv run --extra perception python -m benchmarks.perception.pvqd_voice_quality <pvqd-run-dir>`
- Local unit suite: `uv run pytest -q`
- Local lint: `uv run ruff check src tests benchmarks`
- Local heavy regression gate: `VOCAL_ANALYZER_RUN_REGRESSION=1 uv run pytest -m regression`
- `uv run python -m benchmarks.download`
- `uv run python -m benchmarks.normalize`
- `uv run python -m benchmarks.controls`
- `uv run python -m benchmarks.run`
- `uv run python -m benchmarks.compare stability`
- `uv run python -m benchmarks.compare against-baseline <run_dir> <baseline_name>`

## Artifact Review

- Record the run artifact directory used for review.
- Confirm `metadata.json`, `results.json`, `comparison.json`, `summary.md`, and
  `validation-report.md` exist for gold-standard review runs.
- Confirm `benchmarks/.artifacts/history/history.jsonl` has a row for the reviewed run.
- Confirm the comparison output is clean or explain each failure/warning.

## Baseline Review

- If the PR blesses a new baseline, explain why the previous baseline is no longer correct.
- Confirm baseline changes are isolated in a dedicated commit when possible.
- Confirm baseline artifacts are only under `benchmarks/baselines/public/`.
- Confirm committed baseline metadata records `git.dirty: false`; use
  `--allow-dirty-private-local` only for local-only private baselines that will
  not be committed.
- Generate a delta summary for every blessing and commit it under
  `benchmarks/baselines/deltas/`:
  `uv run python -m benchmarks.baseline_delta <from-baseline> <to-baseline> --out benchmarks/baselines/deltas/<from>-to-<to>.md`

## Risk Review

- Note any gaps still not covered by the harness.
- Call out whether sustained-vowel anchors or private holdout evaluation are still pending.
- State whether any threshold changes are temporary and need recalibration later.
