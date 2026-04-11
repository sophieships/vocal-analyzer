Use `uv`, not bare `python`/`pytest`; canonical verification is `uv run pytest -q` and `ruff check src tests benchmarks`.
Commit style here is small and scoped: `fix(...)`, `test(...)`, `docs(...)`, `feat(...)`.
When both formant modes exist, whole-recording stays the continuity baseline for history/benchmarks/comparisons; per-vowel is additive.
Benchmark normalization intentionally strips raw `vowel_segments`/`vowel_summaries` and compares aggregate metrics only.
When merging PRs, always use `gh pr merge --merge` (merge commit, not squash or rebase).
Benchmark suites (`uv run python -m benchmarks.run`) take 5-10 min; run with `run_in_background` and wait for the completion notification — never poll in a loop.
