# Testing and CI speed hill-climbing plan

Status: normative implementation contract for issues #498–#501.

Baseline date: 2026-08-30 (America/Los_Angeles), commit `7abf05e6`.

## Objective

Shorten the feedback loop without weakening the evidence used to merge or release. The first
milestone is a warm `make verify` p50 at or below 14 seconds; the second is a single-digit to
10-second full gate after the fixture and DSP reductions. Neither is a presumed floor. After each
phase, profile again and recompute the lower bound until the remaining work is genuinely
indivisible or the next experiment costs more to build and maintain than its durable saving.

## Correctness invariants

1. `make verify` remains exhaustive local merge evidence: hooks, ruff, mypy, and the complete
   ordinary pytest inventory. The affected-test command is an inner loop, never merge evidence.
2. Pytest keeps strict marker validation. A misspelled or unregistered marker is a collection
   error.
3. Node-backed tests may skip on an ordinary machine without Node, but CI keeps
   `VOCAL_REQUIRE_GOLDEN=1`; missing Node or jsdom fails loudly instead of silently dropping
   browser coverage.
4. Branch coverage remains enabled with `fail_under = 86`, terminal and XML reports, and Codecov
   upload. Instrumentation may move off the PR critical path, but the definition and scheduled
   reporting signal may not weaken.
5. Benchmark comparisons retain the blessed whole-recording continuity baseline and the exact
   suite/entry inventory. Caches are disposable accelerators: cold and warm runs must make the
   same correctness decision.
6. A sustained workload may leave the ordinary gate only when smaller deterministic tests retain
   its semantic contracts and the real workload remains in an explicit scheduled/manual lane.
7. Timing changes never earn acceptance by collecting fewer tests. Every result records collected,
   passed, skipped, deselected, and failed/error counts.

## Public feedback tiers

| Tier | Purpose | Completeness | Initial budget |
| --- | --- | --- | ---: |
| `make test-changed BASE_REF=...` | developer/model inner loop | conservative impact selection; unknowns fail open | p50 2–5 s for an ordinary single-module edit |
| `make verify` | local merge evidence | complete ordinary test and static inventory | first milestone p50 <=14 s, then <=10 s |
| `make ci` | local equivalent of ordinary hosted CI | complete uninstrumented suite plus repository contracts | ratchet from measured warm baseline |
| `make test-perf` | sustained timing/scaling checks | explicitly marked performance cases | report separately |
| `make test-coverage` | branch-coverage evidence | complete non-regression suite, branch floor 86 | scheduled/manual, not PR critical path |
| Benchmark Smoke | hosted source-change benchmark gate | smoke suite plus blessed comparison | warm p50 <=150 s, stretch 120 s |

The Benchmark Smoke budget is a warm-cache budget. A cold run first pulls 724 MB of third-party
corpus archives, and that transfer is the entire cost: on unchanged benchmark code the same
download took 219 s (2026-08-01), 436 s and 558 s (2026-08-20), then exceeded 20 minutes on
2026-09-17 and was cancelled mid-archive. Cold runs are therefore budgeted only by the job's
`timeout-minutes`, not by a p50; the cache seeding on `main` exists so ordinary PR runs are warm.

Hosted targets, once Actions can start jobs, are p50 <=90 seconds for a relevant PR and a stretch
target of <=60 seconds after topology experiments. Budgets begin report-only. A blocking p95 budget
requires at least 20 representative green hosted samples.

## Measurement protocol

- Use the repository timing wrapper and keep its generated NDJSON out of version control. Each
  record includes the lane; setup/call/teardown and total wall time; aggregate child CPU; exit
  status; Git SHA and dirty state; Python version; requested and observed worker distribution;
  warm/cold label; and the exact pytest outcome inventory.
- Compare one variable at a time. Randomize A/B order and use the same machine, dependency state,
  worker count, and warm/cold classification for both variants.
- Use at least 10 warm full-gate runs for phase decisions. Fixture/process/state changes also get
  at least 30 repeated targeted runs. Report p50, p95, aggregate CPU, slowest test/file/worker, and
  collected/pass/skip/deselect counts.
- Keep a change when the targeted median improves by at least 10% without a p95 regression, or
  when it removes meaningful complexity without making the p95 worse. Revert or record rejected
  experiments that do not meet that bar.
- A cold run starts without the relevant disposable cache. A warm run follows a successful
  identical-input run with dependencies and caches present. Never mix the two populations.
- Timing-wrapper overhead must remain below 5% against the same raw command. Interrupted and failed
  runs are records, not missing data.

## Baseline and targets

The fresh warm observation from 2026-08-30 was `make verify` 31.63 seconds wall, with pytest
reporting 26.10 seconds and 3,193 passed / 16 skipped (3,209 collected). The serial census found
timer-bound jsdom module fixtures at 4.36–5.59 seconds, real perf fixtures at 5.72, 4.30, and 1.26
seconds, analyzer calls up to 1.51 seconds, the practice record-cap test at 1.18 seconds, and two
Studio processes at about 1.16 seconds each.

The program targets:

- timer cleanup and xdist grouping: pytest <=12 seconds and `make verify` p50 <=14 seconds;
- #499 fixture/DSP work: a single-digit to 10-second exhaustive warm verification gate;
- affected-test inner loop: p50 <=2–5 seconds for a normal single-module change;
- hosted relevant PR: p50 <=90 seconds, stretch <=60 seconds;
- warm Benchmark Smoke: p50 <=120–150 seconds, eliminating the repeated 7–9-minute cold path.

## Ordered optimization program

1. Install durable timing and inventory instrumentation.
2. Seed/checkpoint raw and normalized Benchmark Smoke caches from main (#498).
3. Close jsdom windows after serialization and flush stdout before a successful exit.
4. Group expensive module fixtures and tune worker count using a measured 1/2/4/8/12 grid.
5. Separate perf-measure plumbing contracts from sustained work; keep one minimal real smoke.
6. Shorten shared analyzer signals, then lower sample rate only where it is not the contract.
7. Reuse the real docs build, seed the practice cap boundary, and batch Studio scenarios.
8. Move branch coverage off the PR critical path while preserving scheduled/manual reporting.
9. Restore mypy's content-keyed cache and pin contributor verification to Python 3.11.
10. Add conservative, repository-owned affected-test selection that fails open on uncertainty.
11. Re-profile analyzer orchestration and replace only redundant full-pipeline calls with seams.
12. Recompute the floor and A/B CI topology; ship only a measured >=10% relevant-PR win.

Each optimization lands as a small, reversible commit with its before/after evidence recorded on
the owning issue. Hosted claims remain explicitly open while Actions billing prevents fresh jobs.

## Anti-premature-ceiling rule

A slowest worker, file, fixture, or test describes the current partition; it is not a lower bound.
Before stopping, evaluate whether the critical work can be decomposed by behavior, reused safely,
made cheaper at a collaborator boundary, scheduled at item granularity, separated into semantic
and sustained-volume evidence, or overlapped with independent bounded work. The final floor report
must quantify startup/static/DSP lower bounds and list rejected next experiments with their
expected saving and maintenance cost.
