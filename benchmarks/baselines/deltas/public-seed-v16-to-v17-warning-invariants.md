# Baseline delta: `public-seed-v16` → `public-seed-v17`

- Entries in common: 68
- Entries only in `public-seed-v16`: 0
- Entries only in `public-seed-v17`: 1

Note: common-entry metric shifts are included for continuity review. They are
separate from the entry-set change below; this re-bless records the observed
drift while the warning-invariant contract is enforced through
`expected_warnings` reason checks.

## Metric shifts

**Runs** — `benchmarks.baseline_delta` from `benchmarks.run` (`public-seed`), 2026-04-24 at `c78833b6d` → 2026-05-07 at `ee2f1daf1` (dirty tree).

| Metric | Count | Mean Δ | Median Δ | Max \|Δ\| |
|---|---|---|---|---|
| `formants.f1_median` | 67 | +0.44 | +0.00 | 16.60 |
| `formants.f2_median` | 67 | -0.37 | +0.00 | 8.50 |
| `formants.f3_median` | 67 | +0.13 | +0.00 | 2.80 |
| `formants.f4_median` | 67 | -0.06 | +0.00 | 1.50 |
| `formants.formant_ceiling_hz` | 67 | +0.00 | +0.00 | 0.00 |
| `formants.formant_dispersion_hz` | 67 | -0.10 | +0.00 | 4.40 |
| `formants.per_vowel.aggregate.f1_median` | 67 | +1.01 | +0.00 | 23.30 |
| `formants.per_vowel.aggregate.f2_median` | 67 | -0.22 | +0.00 | 14.00 |
| `formants.per_vowel.aggregate.f3_median` | 67 | -0.34 | +0.00 | 14.40 |
| `formants.vtl_cm` | 67 | +0.00 | +0.00 | 0.08 |
| `harmonicity.mean_hnr_db` | 68 | -0.04 | +0.00 | 1.30 |
| `intensity.mean_db` | 68 | +1.27 | +0.00 | 28.86 |
| `pitch.max` | 68 | +0.09 | +0.00 | 9.00 |
| `pitch.mean` | 68 | +0.02 | +0.00 | 0.60 |
| `pitch.median` | 68 | +0.02 | +0.00 | 0.50 |
| `pitch.min` | 68 | +0.04 | +0.00 | 1.00 |
| `pitch.percentage_voiced` | 68 | +0.00 | +0.00 | 0.01 |
| `pitch.range` | 68 | +0.05 | +0.00 | 8.10 |
| `pitch.std_dev` | 68 | +0.00 | +0.00 | 0.30 |
| `pitch.std_dev_semitones` | 68 | -0.00 | +0.00 | 0.04 |
| `sibilants.center_of_gravity_hz` | 54 | -0.01 | +0.00 | 0.10 |
| `sibilants.kurtosis` | 54 | +0.02 | +0.00 | 0.35 |
| `sibilants.skewness` | 54 | +0.00 | +0.00 | 0.05 |
| `sibilants.spread_hz` | 54 | +0.01 | +0.00 | 0.20 |
| `voice_quality.corrected_h1_h2_db` | 67 | -0.00 | +0.00 | 0.10 |
| `voice_quality.cpps_db` | 67 | -0.00 | +0.00 | 0.13 |
| `voice_quality.h1_a3_db` | 67 | +0.02 | +0.00 | 0.82 |
| `voice_quality.raw_h1_h2_db` | 67 | -0.00 | +0.00 | 0.10 |
| `voice_quality.residual_h1_db` | 67 | +0.00 | +0.00 | 0.04 |

## Classification flips

_None._

## Entry changes

Added in `public-seed-v17`:
- `control-high-f0-cmu-bdl-a0001-220hz`
