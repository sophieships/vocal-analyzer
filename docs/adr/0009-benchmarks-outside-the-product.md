# 0009. The benchmark harness stays outside the installed product

Status: accepted, 2026-10-24. Packaging decision updated when the wheel stopped shipping `benchmarks`.
Scenarios: S11, S5, S1.

## Context

The installed benchmark dashboard reads run history and compares saved runs
against blessed baselines. The checkout harness downloads corpora, runs the
engine, and writes those artifacts. Shipping the harness as a top-level
`benchmarks` package made it collide with other packages of that name and
brought manifests and downloaders into the web app's import graph.

## Decision

- The wheel includes `vocal_analyzer.benchmark_reader`, the public baseline
  registry, and the baseline metadata and results used in comparisons.
  `web.benchmark_api` reads artifacts through this package. The checkout
  harness uses the same comparator and suite tolerances.
- The harness stays in `benchmarks/` and drives the engine. The Python import
  contracts prohibit product imports of the harness and preserve the
  harness-to-shell boundary. The realtime websocket performance probe is the
  exception because it measures the server.
- Checkout reads use the baseline tree under `benchmarks/`. Installed reads
  use baseline data bundled with the reader. Installed history and runs
  use the user data directory and honor the benchmark path overrides.
- The harness keeps its own import cycle metrics.

Packaging the reader preserves the dashboard in an installed app and leaves
benchmark execution and corpus handling in the checkout. Keeping the baseline
registry in the checkout gives the harness, release checks, and wheel build
one source for the blessed names.

## Verification

`make fitness` checks the import boundaries. `tests/test_packaging.py`
starts the installed web app from outside the checkout and verifies that
the benchmark API can run without the harness.
