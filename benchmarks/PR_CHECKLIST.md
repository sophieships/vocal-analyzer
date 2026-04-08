# Benchmark PR Checklist

Use this checklist when opening or reviewing benchmark-related pull requests.

## PR Summary

- Explain the regression risk being addressed.
- List the issues closed by the PR.
- List the issues intentionally deferred.
- Call out any changes to corpus membership, tolerances, or baseline bundles.

## Commands Run

- `uv run pytest`
- `uv run python -m benchmarks.download`
- `uv run python -m benchmarks.normalize`
- `uv run python -m benchmarks.controls`
- `uv run python -m benchmarks.run`
- `uv run python -m benchmarks.compare stability`
- `uv run python -m benchmarks.compare against-baseline <run_dir> <baseline_name>`
- `VOCAL_ANALYZER_RUN_REGRESSION=1 uv run pytest -m regression`

## Artifact Review

- Record the run artifact directory used for review.
- Confirm `metadata.json`, `results.json`, `comparison.json`, and `summary.md` exist.
- Confirm `benchmarks/.artifacts/history/history.jsonl` has a row for the reviewed run.
- Confirm the comparison output is clean or explain each failure/warning.

## Baseline Review

- If the PR blesses a new baseline, explain why the previous baseline is no longer correct.
- Confirm baseline changes are isolated in a dedicated commit when possible.
- Confirm baseline artifacts are only under `benchmarks/baselines/public/`.

## Risk Review

- Note any gaps still not covered by the harness.
- Call out whether sustained-vowel anchors or private holdout evaluation are still pending.
- State whether any threshold changes are temporary and need recalibration later.
