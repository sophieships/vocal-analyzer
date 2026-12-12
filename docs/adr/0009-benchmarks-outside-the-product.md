# ADR-0009: Keep the benchmark harness outside the installed product

**Status:** Accepted

## Problem

The installed benchmark dashboard reads run history and compares saved runs against blessed baselines, while the checkout harness downloads corpora, runs the engine in batch, and writes benchmark artifacts. Shipping `benchmarks/` as a top-level package inside the wheel caused name collisions and pulled corpus manifests and downloaders into the web app's import graph.

## Decision

- The wheel ships `src/vocal_analyzer/benchmark_reader/`, the public baseline registry, and the baseline metadata/results required for comparisons. `src/vocal_analyzer/web/benchmark_api.py` reads benchmark data exclusively through `benchmark_reader`; the checkout harness uses the same comparator and suite tolerances.
- The harness stays in `benchmarks/` and calls the engine as a library. `.importlinter` forbids product imports from `benchmarks` and preserves the harness-to-shell boundary (with the realtime WebSocket performance probe as the single explicit exemption because it measures the server).
- Checkout reads use `benchmarks/baselines/`; installed reads use the bundled reader data. Installed runs and history live in the user data directory and honor benchmark path overrides.
- `benchmarks/` tracks its own import-cycle metrics in `.repo-gates.toml`.

## Rejected options

- **Bundling the full `benchmarks/` harness inside the wheel:** Rejected because it creates a generic top-level `benchmarks` package collision and couples runtime installs to corpus downloaders and manifests.
- **Removing benchmark viewing from the installed app:** Rejected because the installed web UI provides a read-only view over public baselines and local runs.

## Verification

`make fitness` enforces the import boundaries via `.importlinter`. `tests/test_packaging.py` boots the installed web app outside the repository checkout and verifies the benchmark API serves baseline data without `benchmarks/`.

## Revisit trigger

Splitting the benchmark harness into a separate repository or dropping the installed read-only benchmark view.
