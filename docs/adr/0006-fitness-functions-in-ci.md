# 0006. Layering and ratchet contracts run in CI through repo-gates

Status: accepted, 2026-10-24 (proposed 2026-10-23; revised after crosscheck rounds 1 and 2). Deciders: Sophie. Scenarios: S6, S11, S5.

## Context

No structural check exists on main: no import-linter, no dependency-cruiser, `.repo-gates.toml` holds only
`version`. The metrics ratchet (branch `ship-998`, commit `793073be`) adds a `[metrics]` section with a baseline JSON
(`scripts/metrics-baseline.json`: import cycles by package, clone tokens, vulture and knip findings,
over-cap files, mutation scores) and a ratchet that fails a PR whose number rises. The contracts written for
this design fail today at 12 direct Python imports plus one indirect chain, and 11 TypeScript edges (ADR
0002). import-linter 2.15 treats an `ignore_imports` entry that no longer matches as an error
(`unmatched_ignore_imports_alerting` defaults to `error`), and dependency-cruiser has a known-violations
file (`--ignore-known`) with the same property.

## Decision

Two kinds of gate, both run by repo-gates on every PR:

1. Contracts land **now**, in one PR, as the target rules plus an explicit list of the known violations:
   `.importlinter` at the repo root with `ignore_imports` entries for the 12 direct edges, and
   `web/.dependency-cruiser.cjs` with a `.dependency-cruiser-known-violations.json` for the 11 edges. Both
   tools fail when an entry stops matching, so each ADR 0002 move PR must delete its entries, and a PR
   cannot swap one violation for another of the same count (what a count-only ratchet allows). CI runs
   both through repo-gates on every PR.
2. Ratchet (`scripts/metrics-baseline.json` in the metrics ratchet's shape, extended by two counters:
   `python.import_contract_violations` and `web.import_contract_violations`, 13 and 11 today, counting
   the ignore entries). A PR may lower a number and must then re-bless the baseline in the same PR; it
   may not raise one without the maintainer-only override label the metrics ratchet defines for loosening. 
   `2026-10-23-architecture-design/fitness/metrics-baseline.json` in the design folder is the proposed file, with `recorded_scope` saying
   which numbers were measured at `3218a0d9` by this design and which carry over from the metrics ratchet's `793073be`
   run (25 minutes older than `3218a0d9`, same day).

repo-gates needs two tool adapters (`import-linter` and `dependency-cruiser` with a count of violations);
`2026-10-23-architecture-design/fitness/repo-gates-metrics.toml` is the proposed `[metrics.metric."…"]` block. The contract files are
copied into the repo unchanged from `2026-10-23-architecture-design/fitness/`.

## Alternatives considered

- Contracts committed only with the last move, counts ratcheted meanwhile (the first version of this
  ADR). Rejected: a stale ignore entry cannot survive in import-linter 2.15, which removes the reason to
  wait, and a count-only ratchet lets a PR trade one violation for another.
- A single "no cycles" metric (what the metrics ratchet has). Rejected as the only gate: cycles are 3 of the 24 findings.

## Scenario scoring

| S1 | S2 | S3 | S4 | S5 | S6 | S7 | S8 | S9 | S10 | S11 | S12 | S13 | S14 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 0 | 0 | 0 | + | + | 0 | 0 | 0 | 0 | + | 0 | 0 | 0 |

## Sensitivity and tradeoff points

Sensitivity: the ratchet is only as honest as `recorded_scope`; a count measured on a different tree is
not comparable (the metrics ratchet's clone and mutation numbers are from `793073be`, 25 minutes older than main, same day). Tradeoff:
CI time on the fleet runner; import-linter ran in 0.12 s and dependency-cruiser in 0.63 s wall on this
machine (1 run each, not timed on the runner); mutation scores are not run per PR (the metrics ratchet keeps them as a
blessed number).

## Risks and non-risks

Risk: overrides become routine. Mitigation: the override label is maintainer-only, as repo-gates does for
size. Non-risk: false positives from type-only imports; every dependency-cruiser rule here excludes
type-only edges, which is why `no-circular` reports 1 cycle where madge reports 2; the madge counter
stays in the ratchet and ADR 0002 moves the `BrowserStore` type so both read 0.

## Assumptions

The metrics ratchet merges in its current shape; if its JSON shape changes, the two new counters move with it.

## Falsifiable prediction

Within 60 days of the contracts landing, no PR raises either `import_contract_violations` counter, and
the number of distinct commits whose subject starts with `fix` and that touch any file under
`src/vocal_analyzer/storage/` or `web/app/storage/` (including files moved there by ADR 0002) in the 90
days after the last ADR 0002 move is below 55, the same count for the 90 days before `42e03a66` (lane 05
`2026-10-22-architecture-recovery/05-history/all_history.jsonl`; 57 with merges). If the count is not lower, layering was not the cause of those
fixes; the total commit count on the same paths is reported beside it.

## Revisit trigger

repo-gates gains native import-contract support (then the adapters go), or the ratchet blocks more than one
PR a month for reasons unrelated to structure.

## Evidence

`2026-10-23-architecture-design/fitness/.importlinter`, `2026-10-23-architecture-design/fitness/.dependency-cruiser.cjs`, `2026-10-23-architecture-design/fitness/*-main-3218a0d9.txt`,
`2026-10-23-architecture-design/fitness/metrics-baseline.json`; `scripts/metrics-baseline.json` and
`.repo-gates.toml` at `793073be`; lane 05 CSV (`2026-10-22-architecture-recovery/05-history/bugfix_hotspots_90d.csv`).
