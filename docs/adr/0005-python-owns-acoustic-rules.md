# ADR-0005: Share acoustic rules and generate browser constants

**Status:** Accepted, amended for saved analysis by [ADR 0012](0012-rust-estimator-core.md)

## Problem

Duplicating acoustic formulas and constants by hand in both Python and TypeScript causes silent numerical and rounding drift—for example, apparent tract length (`vtl_cm`) previously existed in three places with differing caps and rounding rules.

## Decision

1. **Single Python conversion:** `src/vocal_analyzer/models/acoustics.py:vtl_cm_from_dispersion(d)` is the sole apparent-tract-length conversion (`35000 / (2 * d)`, rounded to two decimal places with Python round-half-even, uncapped). `engine/formants.py` applies `MAX_CREDIBLE_VTL_CM` (25 cm) only when storing whole-recording values; model validation and UI displays use the uncapped conversion.
2. **Uncapped TypeScript display with Python rounding:** TypeScript's `vtlCm` implements the uncapped conversion using Python round-half-even semantics (`roundLikePython`), then display sites round to one decimal place. Leaving the display conversion uncapped is required because per-frame timeline contours regularly drop below 700 Hz (> 25 cm); returning `null` there would collapse timeline lane bounds.
3. **Generated constants and parity fixtures:** `scripts/generate_acoustics_ts.py` generates `web/app/application/acoustics.generated.ts` from Python definitions and is checked in CI by `make check-contracts`. `tests/test_models/test_vtl_parity_fixture.py` generates a 202-row parity fixture (`tests/fixtures/web/vtl-parity.json`, including exact half-even ties and 700 Hz boundary neighbors) asserted by `tests/test_web/vtl-parity.test.ts`.
4. **Saved measurements** run in the MIT Rust core through PyO3 and the bundled WebAssembly module. The core owns pitch and formant estimators, ceiling search decisions, vowel aggregation, evidence and presentation. Python exports the version tables, vowel labels, chart templates and ranges in the browser catalog. The hosts sequence the measurements and assemble the same saved report. [ADR 0007](0007-runtime-parity.md) defines the parity gate.

## Rejected options

- **Hand-maintained duplicate constants with tests only:** Rejected because a generated file checked by `make check-contracts` prevents manual edits from drifting silently.
- **A custom DSL generating both Python and TypeScript code:** Rejected as over-engineered for a single closed-form conversion; revisit if several closed-form UI formulas emerge.
- **Loading Pyodide on the UI thread for synchronous display math:** Rejected due to ~0.9 s cold start, turning synchronous UI helpers async, and pulling the WASM runtime into the installed app's browser tab.
- **Capping `vtlCm` at 25 cm in TypeScript:** Rejected because low-dispersion timeline frames (`< 700 Hz`) would turn `null` and distort timeline bounds.

## Verification

`make check-contracts` runs `scripts/generate_acoustics_ts.py --check`. `tests/test_web/vtl-parity.test.ts` asserts 202/202 exact matches against `tests/fixtures/web/vtl-parity.json`, and timeline tests verify `< 700 Hz` frames render uncapped cm bounds.

## Revisit trigger

A UI-thread acoustic calculation requiring NumPy, or a third closed-form acoustic formula duplicated across Python and TypeScript.
