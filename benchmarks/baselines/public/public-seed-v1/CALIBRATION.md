# Public Seed V1 Calibration

- Baseline run: `20260405T094719Z-350c515`
- Branch: `feat/science-benchmarks-docs`
- Git SHA: `350c5152dc14def0c0c088862ecb37743e3bdb42`
- Machine: <machine>
- Python: `3.14.2`
- Parselmouth: `0.4.7`

## Stability

Two same-machine reruns of the full `public_seed` suite produced exact normalized payload matches after stripping non-semantic fields (`timestamp` and path metadata).

- First run: `20260405T094742Z-350c515`
- Second run: `20260405T094749Z-350c515`
- Result: `passed=true`, `mismatches=0`

## Tolerance Note

Because the same-machine stability check was bit-exact, the current tolerances remain conservative policy floors rather than empirically widened drift bands. They are intended to catch meaningful regressions while we stay on one pinned local environment.

## Relation Note

The blessed baseline carries five non-blocking relation warnings:

- `emov-bea-emotion`: amused delivery did not raise `pitch.std_dev_semitones` above neutral on this seed clip pair.
- `emov-bea-emotion`: anger did not raise `pitch.std_dev_semitones` above neutral on this seed clip pair.
- `emov-jenie-emotion`: amused delivery did not raise `pitch.std_dev_semitones` above neutral on this seed clip pair.
- `emov-jenie-emotion`: anger did not raise `pitch.std_dev_semitones` above neutral on this seed clip pair.
- `emov-sam-emotion`: anger did not raise `pitch.std_dev_semitones` above neutral on this seed clip pair.

That warning is preserved as benchmark context rather than treated as a merge blocker.
