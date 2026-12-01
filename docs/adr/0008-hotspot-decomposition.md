# 0008. Decompose the four hotspots in a fixed order, each behind an existing gate

Status: accepted, 2026-10-24 (proposed 2026-10-23; revised after crosscheck rounds 1 and 2). Deciders: Sophie (`2026-10-22-architecture-recovery/ordering.md` §3 item 4). Scenarios: S6, S11, S5, S9.

## Context

Lane 05 (90 days to `16d30336`): `practice.ts` 21 fix commits, `storage/store.ts` 18, `storage/jobs.py` 16,
`home.ts` 13, `analyzer.py` 12, `analysis_runtime.py` 12. Lane 08 lists 10 functions over the cap in the five files this ADR decomposes: `build_metric_displays`
622 lines (`summaries/metric_registry.py:500–1121`); `analyze_workspace` 237 and `_build_metric_evidence`
in `analyzer.py`; `build` 376, `finishSession`, `startTake`, `makeGauge`, `watchSavedAnalysis` in
`practice.ts`; `drawTrendChart`, `renderRecordings` in `home.ts`; none in `jobs.py`. Together the five
files had 68 fix commits (66 distinct) in lane 05's 90 days. Lane 20: mutation score 0.7352 Python / 0.4495 web; survivors cluster in
these functions. Two chains are in flight on `practice.ts`: cents scoring (merged in `b54e39637`) and
practice storage (a chain of four PRs toward one record store and one take log).

## Decision

Order, one PR each under the size block, each judged by a gate that already exists:

1. `summaries/metric_registry.py` `build_metric_displays` → a table of metric descriptors (key, family,
   unit, tier rule, descriptor function) iterated by a 40-line function. Gate: the parity gate and
   the presentation golden files; the benchmark self-comparison must not change. This goes first because
   every metric PR touches it and it is the Q10 path in lane 09.
2. `storage/jobs.py` migrations (ADR 0003) and the headline-key import (ADR 0002). Gate: the snapshot
   round trip.
3. `engine/analyzer.py`: `analyze_workspace` becomes a sequence of named stage functions with one settings
   resolution at the top and the provenance stamp (ADR 0004) at the end. Gate: parity run + benchmarks.
4. `web/app/practice.ts` and `home.ts`, only after the practice storage chain's last PR merges: `practice.ts build` splits along
   the existing `practice/` modules (recap, take-context, gauges); `home.ts` loses the `studio/app.ts` cycle
   (ADR 0002). Gate: DOM goldens (`web-dom-tests`) and the Playwright e2e run.

`storage/store.ts` is not split; its fix rate falls under ADR 0003's owner rule and the practice storage chain's move of
practice records out of it. Step 1 is also the lever for lane 09's Q10 (which files a new metric
touches): the table plus the existing `metric-change` skill make the answer a list.

## Alternatives considered

- Split `practice.ts` now (ordering §3 item 4's other option). Rejected: two open chains touch it; a split
  under them costs a rebase per PR in each chain.
- One large refactor PR per file. Rejected by the repo's size block (1,200 new production lines) and by the
  revert cost.

## Scenario scoring

| S1 | S2 | S3 | S4 | S5 | S6 | S7 | S8 | S9 | S10 | S11 | S12 | S13 | S14 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 0 | 0 | 0 | + | + | 0 | 0 | 0 | 0 | + | 0 | 0 | 0 |

## Sensitivity and tradeoff points

Sensitivity: step 1's table must reproduce the current descriptor strings byte for byte, or the goldens
and the parity gate both fail for a non-metric reason. Tradeoff: step 4 waits on the practice storage chain; in the meantime
`practice.ts` keeps its fix rate.

## Risks and non-risks

Risk: a table-driven `build_metric_displays` hides per-metric special cases in lambdas. Mitigation: a metric
with a special case gets a named function in the table, with a test.
Non-risk: performance of the realtime path; `realtime_websocket` is not in this list (its 162 lines are
protocol handling and lane 05 shows 4 fixes on `realtime_api.py` against 12–21 on the four files above).

## Assumptions

The practice storage chain finishes before the fourth step; the DOM-golden harness covers practice and home.

## Falsifiable prediction

Lane 08's over-cap function count (functions over 100 lines, `2026-10-22-architecture-recovery/08-over-cap/large-functions.csv`) for the five files
and the files their code moves into goes from 10 to 0; the Python mutation score for `summaries` rises
above 0.80 (from 0.5458 in lane 20's `2026-10-22-architecture-recovery/20-mutation/baseline.json`); and the number of distinct fix commits touching
the five files or their destination files in the 90 days after step 4 is below 33 (half of 66). The
population is the five files plus every file created by splitting them, so relocation alone cannot
improve the count.

## Revisit trigger

Step 1 fails to reproduce the goldens within one PR, which would mean the descriptors carry state the
table cannot express.

## Evidence

Lane 05 `2026-10-22-architecture-recovery/05-history/bugfix_hotspots_90d.csv`; lane 08 `2026-10-22-architecture-recovery/08-over-cap/large-functions.csv`; lane 20 `2026-10-22-architecture-recovery/20-mutation/baseline.json`;
`summaries/metric_registry.py:500–1121`; `engine/analyzer.py`; merge `b54e39637`; `2026-10-23-architecture-design/crosscheck/README.md` A6, A9.
