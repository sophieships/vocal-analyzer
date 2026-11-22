# 0009. The benchmark harness enters the product through one adapter and never imports the shells

Status: accepted, 2026-10-24 (proposed 2026-10-23; revised after crosscheck rounds 1 and 2). Deciders: Sophie. Scenarios: S11, S5, S1.

## Context

`benchmarks/` is at the repo root beside `src/` and **ships in the wheel**: `pyproject.toml:50` lists
`packages = ["src/vocal_analyzer", "benchmarks"]` and `docs/ARCHITECTURE.md:81` says its modules and
public baselines ship for the benchmark dashboard. `web/benchmark_api.py:15–27` imports eight of its
modules (`compare`, `history`, `metric_lookup`, `paths`, `perf.history`, `perf.paths`, `suites`,
`tolerances`) and `web/app.py:29` mounts the router unconditionally. The harness itself imports the
product in 48 statements (23 from `engine`, 5 each from `perception` and `summaries`, 4 from `models`,
3 each from `realtime` and `exercises`, 1 each from `synthesis` and `visualizations`, and the perf
websocket runner's 3) and, in `benchmarks/perf/realtime_websocket.py:20–22`, drives the server and the
job store for a websocket perf run. It holds one import cycle of 8 modules, `suites.py:11` →
`manifest_gold_standard.py:18` → `validation/synthetic_formants.py:14` → `reporting.py:112` → `suites`
(`suite_lane`, lazily imported); `paths.py:57` → `suites` is a separate wrong-direction edge. Benchmarks are the continuity instrument (S1): blessed baselines,
the self-comparison and the PVQD validation.

## Decision

1. `benchmarks` stays in the wheel; the dashboard is a product feature.
2. Exactly one product module imports it: `web.benchmark_api`. The import-linter contract
   `benchmarks-enter-through-one-adapter` forbids every other `vocal_analyzer → benchmarks` import
   (kept on main today). PR #1039 ignores the adapter's imports with one wildcard,
   `web.benchmark_api -> benchmarks.**`, under which seven of the eight could disappear without a
   failure; the first ADR 0002 move PR names the eight individually, so each allowance fails when it
   goes stale.
3. The harness drives the engine, never the shells: the contract `benchmarks-below-the-shells` forbids
   `benchmarks → vocal_analyzer.{web,cli,storage}`, with the perf websocket runner's three imports
   ignored by name because driving the server is what that runner measures. On main the contract reports
   one indirect chain through the edge `engine.analyzer → engine.native_inference` (`analyzer.py:844`) to
   `storage.enrollments`; the harness module it names varies between runs (`run`, `sensitivity`,
   `perf.measure`, `f1_bias_survey`), since six harness modules import the analyzer. ADR 0002's move of
   `native_inference` out of the engine removes the edge; moving the import between functions of
   `analyzer.py` would not.
4. `benchmarks/paths.py:57`'s lazy import of `suites` moves to the caller (`benchmark-paths-are-a-leaf`),
   and `suite_lane` moves from `suites` to `benchmarks/models.py` so `reporting.py:112` no longer closes
   the cycle (ADR 0002's table).
5. `benchmarks` keeps its own ratchet counters in #998's baseline (`benchmarks.import_cycles` and
   friends).

## Alternatives considered

- Take `benchmarks` out of the wheel and mount the router only when importable (the first version of this
  ADR). Rejected: the dashboard would disappear from a `pip` install, and any conditional mount inside
  `vocal_analyzer` still imports `benchmarks`, which the contract it proposed forbade; the only way to
  pass it would have been an `importlib` string import that hides the edge.
- Move `benchmarks/` into `src/vocal_analyzer/benchmarks`. Rejected: nothing improves except the path;
  the harness would still import the engine and the contracts would still be needed, and the browser
  package (`build.py:277–328`) would have to exclude it.
- No contract, status quo. Rejected: the 48 harness→product imports and the one product→harness adapter
  are fine as long as they stay that way; the contract is what keeps a second adapter or a
  `benchmarks → web` import from appearing without review.

## Scenario scoring

| S1 | S2 | S3 | S4 | S5 | S6 | S7 | S8 | S9 | S10 | S11 | S12 | S13 | S14 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 0 | 0 | 0 | + | + | 0 | 0 | 0 | 0 | + | 0 | 0 | 0 |

## Sensitivity and tradeoff points

Sensitivity: S1 is unaffected; the harness and the baselines do not move. Tradeoff: eleven named
ignores in the contract file (eight `benchmark_api` imports, three perf-runner imports) are allowances
by design and must be read as such; once each is named individually, import-linter fails the contract
when any one disappears, so none can go stale silently.

## Risks and non-risks

Risk: the `benchmark_api` router grows into a second place where benchmark logic lives. Mitigation: it
is an adapter; logic goes into `benchmarks/` and the router calls it (lane 02 already lists it as thin).
Non-risk: the browser package; `build.py` packages `src/vocal_analyzer` only and `benchmark_api` is
never imported by `browser_entry.py`.

## Assumptions

`pyproject.toml:50–56` and the force-included PVQD reports stay as they are; the wheel size is accepted
(it is today).

## Falsifiable prediction

Both benchmarks contracts report 0 violations after ADR 0002's `native_inference` move (the single
indirect chain is the only finding today), `benchmarks.import_cycles` reads 0 after the `suite_lane`
move, and both stay there; `grep -rl "^from benchmarks\|^import benchmarks" src/` lists
exactly `src/vocal_analyzer/web/benchmark_api.py`.

## Revisit trigger

A product feature that needs a benchmark baseline at runtime beyond the dashboard (for example showing a
user where they sit against the PVQD distribution); then that baseline becomes catalog data and the
adapter shrinks.

## Evidence

`pyproject.toml:44–56`; `docs/ARCHITECTURE.md:81`; `web/app.py:29`; `web/benchmark_api.py:15–27`;
`benchmarks/perf/realtime_websocket.py:20–22`; `benchmarks/paths.py:57`;
`2026-10-23-architecture-design/fitness/import-linter-main-3218a0d9.txt`; `2026-10-23-architecture-design/crosscheck/README.md` A1 and round 2 findings R2-1, R2-6,
R2-12.
