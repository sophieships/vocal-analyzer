# Public Seed V1 Calibration

- Baseline run: `20260330T231025Z-91a3a6c`
- Branch: `feat/local-regression-harness-v1`
- Git SHA: `91a3a6c444aaf78a37b2c5cf4486b8c18ab47632`
- Machine: `mac.lan`
- Python: `3.14.2`
- Parselmouth: `0.4.7`

## Stability

Two same-machine reruns of the full `public_seed` suite produced exact normalized payload matches after stripping non-semantic fields (`timestamp` and path metadata).

- First run: `20260330T231039Z-91a3a6c`
- Second run: `20260330T231045Z-91a3a6c`
- Result: `passed=true`, `mismatches=0`

## Tolerance Note

Because the same-machine stability check was bit-exact, the current tolerances remain conservative policy floors rather than empirically widened drift bands. They are intended to catch meaningful regressions while we stay on one pinned local environment.

## Relation Note

The blessed baseline carries one non-blocking relation warning:

- `emov-sam-emotion`: anger did not raise `pitch.std_dev` above neutral on this seed clip pair.

That warning is preserved as benchmark context rather than treated as a merge blocker.
