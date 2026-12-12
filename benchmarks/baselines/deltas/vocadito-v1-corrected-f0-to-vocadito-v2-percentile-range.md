# Baseline delta: `vocadito-v1-corrected-f0` → `vocadito-v2-percentile-range`

Pitch range now measures the span from the 5th to the 95th percentile of voiced frames. This reduces sensitivity to isolated frames and small shifts in the adaptive Praat frame grid (#59).

Run `20261202T215032Z-75f3e50c` used `make bench-compare SUITE=vocadito CORRIDOR=off` on macOS arm64 on 2026-12-02 (UTC), from commit `75f3e50c3f4c3208cfd2bc11ac5b0d5b9d87d301`.

- Entries in common: 40
- Entries only in `vocadito-v1-corrected-f0`: 0
- Entries only in `vocadito-v2-percentile-range`: 0

## Metric shifts

| Metric | Count | Mean Δ | Median Δ | Max \|Δ\| |
|---|---|---|---|---|
| `formants.f1_median` | 40 | +0.00 | +0.00 | 0.00 |
| `formants.f2_median` | 40 | +0.00 | +0.00 | 0.00 |
| `formants.f3_median` | 40 | +0.00 | +0.00 | 0.00 |
| `formants.f4_median` | 40 | +0.00 | +0.00 | 0.00 |
| `formants.formant_ceiling_hz` | 40 | +0.00 | +0.00 | 0.00 |
| `formants.formant_dispersion_hz` | 40 | +0.00 | +0.00 | 0.00 |
| `formants.per_vowel.aggregate.f1_median` | 40 | +0.00 | +0.00 | 0.00 |
| `formants.per_vowel.aggregate.f2_median` | 40 | +0.00 | +0.00 | 0.00 |
| `formants.per_vowel.aggregate.f3_median` | 40 | +0.00 | +0.00 | 0.00 |
| `formants.vtl_cm` | 40 | +0.00 | +0.00 | 0.00 |
| `harmonicity.mean_hnr_db` | 40 | +0.00 | +0.00 | 0.00 |
| `intensity.mean_db` | 40 | +0.00 | +0.00 | 0.00 |
| `pitch.max` | 40 | +0.00 | +0.00 | 0.00 |
| `pitch.mean` | 40 | +0.00 | +0.00 | 0.00 |
| `pitch.median` | 40 | +0.00 | +0.00 | 0.00 |
| `pitch.min` | 40 | +0.00 | +0.00 | 0.00 |
| `pitch.percentage_voiced` | 40 | +0.00 | +0.00 | 0.00 |
| `pitch.range` | 40 | -54.40 | -49.15 | 129.60 |
| `pitch.std_dev` | 40 | +0.00 | +0.00 | 0.00 |
| `pitch.std_dev_semitones` | 40 | +0.00 | +0.00 | 0.00 |
| `sibilants.center_of_gravity_hz` | 35 | +0.00 | +0.00 | 0.00 |
| `sibilants.kurtosis` | 35 | +0.00 | +0.00 | 0.00 |
| `sibilants.skewness` | 35 | +0.00 | +0.00 | 0.00 |
| `sibilants.spread_hz` | 35 | +0.00 | +0.00 | 0.00 |
| `voice_quality.alpha_ratio_db` | 40 | +0.00 | +0.00 | 0.00 |
| `voice_quality.corrected_h1_h2_db` | 40 | +0.00 | +0.00 | 0.00 |
| `voice_quality.cpps_db` | 40 | -0.00 | +0.00 | 0.01 |
| `voice_quality.h1_a3_db` | 40 | +0.00 | +0.00 | 0.00 |
| `voice_quality.hammarberg_index_db` | 40 | +0.00 | +0.00 | 0.00 |
| `voice_quality.jitter_local_percent` | 40 | +0.00 | +0.00 | 0.00 |
| `voice_quality.raw_h1_h2_db` | 40 | +0.00 | +0.00 | 0.00 |
| `voice_quality.shimmer_local_percent` | 40 | +0.00 | +0.00 | 0.00 |
| `voice_quality.spectral_slope_db_per_oct` | 40 | +0.00 | +0.00 | 0.00 |

## Classification flips

_None._
