# 0005. Python owns every acoustic rule; TypeScript receives generated constants and parity fixtures

Status: accepted, 2026-10-24 (proposed 2026-10-23; revised after crosscheck rounds 1 and 2). Deciders: Sophie (`2026-10-22-architecture-recovery/ordering.md` §3 item 1). Points 1–2 implemented by merge `e0e49c416`. Scenarios: S4, S6, S1.

## Context

`2026-10-23-architecture-design/convergence.md`: the vocal-tract-length rule exists three times. `engine/formants.py:95–113`
(`_dispersion_and_vtl`: `round(35000 / (2·d), 2)`, then discarded above `MAX_CREDIBLE_VTL_CM` 25 cm) is
what the engine stores. `models/results.py:97` (`_expected_vtl_cm`, the same formula without the cap) is a
validation check: `WholeRecordingFormantAnalysis.__post_init__` (`results.py:230`) rejects a stored
`vtl_cm` above 25 cm (`:248–251`) or more than 0.05 cm from it (`:252–256`), so the cap is a read-time
model rule as well as an engine write rule; the `vtl_cm` property at `:577` returns the stored value.
`web/app/settings-logic.ts:66–69` (`17500 / d` rounded to 1 dp, no cap) is the display conversion, used by
8 production call sites (`settings.ts:492` twice, `settings-logic.ts:85, 99, 100`, `studio/timeline.ts:325,
430`, `practice/resonance-unit.ts:19`; the other references are tests) including the Studio timeline, which
converts every contour frame and the lane extent (`timeline.ts:325, 430`, the latter behind a non-null
assertion that TypeScript erases). On the 10,040-input reference set the browser copy matches the engine's stored
value on 833 inputs; of the 9,207 mismatches, 1,819 are inputs the engine discards by the cap and 7,388
are rounding.

## Decision

1. One conversion function in `models/acoustics.py`, `vtl_cm_from_dispersion(d)` (two decimals,
   Python rounding, no cap), used by `formants._dispersion_and_vtl` (which applies the cap when storing)
   and by `results._expected_vtl_cm` (validation, uncapped). This removes a duplicate without adding a
   `models → engine` import.
2. TypeScript's `vtlCm` implements the **uncapped** conversion with Python's rounding (two decimals,
   round-half-even on the exact binary value). The one-decimal readouts (home, Studio headline, practice
   gauge, sketch) then round that value again, so about 5% of inputs show a different tenth than today
   (8,993 of 180,001 on a 0.01 Hz grid over 700–2500 Hz; 1103.76 Hz: 15.9 → 15.8), which is the value the
   engine stores rounded for display; the Settings band hint, which printed the raw value, formats to one
   decimal through `vtlBandHint`. The display needs a value for every positive dispersion (the timeline's per-frame contours go below 700 Hz in 9.4%
   of the snapshot's voiced frames, 50,705 of 541,975, so a capped `vtlCm` would return `null` into
   `timeline.ts:430`'s assertion). The cap is the engine's rule about what to store, already applied to
   the stored whole-recording value the UI reads. Measured: the uncapped variant matches the
   validation semantics on 10,040/10,040 inputs and the engine's stored pair on 8,221 (the 1,819
   capped inputs differ, as intended), 91.5 ns per call median of 5 × 10⁶ (88.2–92.2)
   (`2026-10-23-architecture-design/spikes/vtl/bench-uncapped.json`).
3. Constants (`35000`, `25`, band edges, unit factors) are generated into `web/app/application/` from the
   Python definitions by the existing contract pipeline (`generate.mjs` with `--check` in
   `make check-contracts`). The generator (spike 1, `scripts/generate_acoustics_ts.py`) also holds the
   TypeScript template for the rounding and the division. That template is a second statement of the
   formula, kept in the Python tree beside the engine's; the Python-written parity fixture is what
   detects drift between them (`tests/test_models/test_vtl_parity_fixture.py` writes
   `tests/fixtures/web/vtl-parity.json` with the uncapped rule, 202 rows: a 300–3000 Hz sweep, the 20
   distinct real values, 48 exact ties and the 700 Hz neighbors; `tests/test_web/vtl-parity.test.ts`
   asserts it; spike 3's fixture used the capped engine function and could not judge this rule). The
   generator PR wires `--check` into `make check-contracts` (spike 1's patch did not touch the Makefile). The
   fixture, not the generator, is the ownership mechanism for the formula; the generator owns the
   constants.
4. Engine computations (pitch, formants, voice quality, per-vowel, presentation of a saved result) run
   in the Pyodide worker only. The UI thread never loads Pyodide.

   [ADR 0012](0012-rust-estimator-core.md) supersedes this point for the live path. Its proposed
   amendment covers the exercise list and its goal-profile rules.

First PR: the `vtlCm` fix (uncapped, Python rounding) with the fixture and the `models/acoustics.py`
consolidation. Second PR: the generator, routed through the catalog when a second constant set needs it.

## Alternatives considered

- Both copies with parity tests as the end state, no generator (spike 3 alone). For the formula this is
  what point 3 amounts to; the generator adds single ownership of the constants and a `--check` that a
  hand edit of the generated file fails. Rejected only as the end state for constants.
- A declarative rule format from which both the Python and the TypeScript expressions are generated.
  Rejected for one formula; revisit if a third closed form appears.
- Pyodide for UI math (spike 2 alone). Rejected: 0.9 s cold start in node (5 runs, 875–1,017 ms),
  2.4 µs per call, 8 synchronous call sites turned asynchronous, and the installed app's UI would need
  the 22 MB runtime in a desktop tab or a new server endpoint per display rule.
- Capped `vtlCm` in TypeScript (the spikes as built). Rejected after the timeline finding above.

## Scenario scoring

| S1 | S2 | S3 | S4 | S5 | S6 | S7 | S8 | S9 | S10 | S11 | S12 | S13 | S14 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| + | 0 | 0 | + | + | + | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

## Sensitivity and tradeoff points

Sensitivity: S4 is sensitive to rounding semantics; `roundLikePython2` reproduces round-half-even on the
exact binary value and the fixture's 202 rows include the exact-tie inputs. Tradeoff: 90 ns per call
against 9 ns; irrelevant at the call rates in `settings-logic.ts` and the timeline (a few thousand frames
per render).

## Risks and non-risks

Risk: a generated file edited by hand. Mitigation: `--check` in `make check-contracts`.
Risk: the 10,040-row reference lives in the owner's local evidence folder, outside CI. The in-repo judge is the 202-row fixture;
the reference run is repeated by hand per ADR 0005 PR and its result recorded in the PR body.
Non-risk: bundle size (+180 to +269 bytes measured, 2 runs each).

## Assumptions

The catalog pipeline accepts a constants section; until then the generator writes
`application/acoustics.generated.ts` directly.

## Falsifiable prediction

`tests/test_web/vtl-parity.test.ts` passes (202/202) on every PR; the hand-run reference set reports
10,040/10,040 against the validation semantics for each ADR 0005 PR (`e0e49c416`: 10,040/10,040); the Studio
timeline test renders a contour with a 600 Hz stretch in cm and asserts the converted frames (29.17 cm
at 600 Hz, 17.5 cm at 1000 Hz) and the lane bounds, because a capped `vtlCm` throws nothing: `laneBounds`
(`timeline-math.ts:244`) turns a null into 0 and the lane stretches toward 0 cm (the test from `e0e49c416` fails
at three assertions with a capped variant); and no new hand-maintained Python↔TypeScript constant pair
is added (count by grepping `web/app` for the numeric literals of `models/acoustics.py`; after `e0e49c416`
the count is one, `VTL_SPEED_OF_SOUND_CM_S` = 35000 in `settings-logic.ts`, which the generator PR
replaces).

## Revisit trigger

A rule needing NumPy on the UI thread, the installed app dropping its own UI, or a third closed form.

## Evidence

`2026-10-23-architecture-design/spikes/vtl/bench-main-baseline.json`, `bench-gen.json`, `bench-parity.json`, `bench-uncapped.json`,
`diff-*.numstat`, `diff-*.patch`; `settings-logic.ts:61–69`; `studio/timeline.ts:325, 430`;
`engine/formants.py:95–113`; `models/results.py:97, 230, 246–256, 577`; `2026-10-23-architecture-design/crosscheck/README.md` A4,
U-X6, U-C7 and round 2 findings R2-10, R2-11; merge `e0e49c416`.
