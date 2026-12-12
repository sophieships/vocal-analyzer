# Baseline delta: `pvqd-rated-v0.5-androgynous-bin` → `pvqd-pilot-v0.6-percentile-range`

Pitch range now measures the span from the 5th to the 95th percentile of voiced frames. This reduces sensitivity to isolated frames and small shifts in the adaptive Praat frame grid (#59).

Run `20261202T214723Z-9e853c44` used `make bench-compare SUITE=pvqd-pilot CORRIDOR=off` on macOS arm64 on 2026-12-02 (UTC), from commit `9e853c44fdb57e1721b513137bb44dc210bde526`.

- Entries in common: 296
- Entries only in `pvqd-rated-v0.5-androgynous-bin`: 0
- Entries only in `pvqd-pilot-v0.6-percentile-range`: 0

## Metric shifts

| Metric | Count | Mean Δ | Median Δ | Max \|Δ\| |
|---|---|---|---|---|
| `formants.f1_median` | 296 | +0.00 | +0.00 | 0.00 |
| `formants.f2_median` | 296 | +0.00 | +0.00 | 0.00 |
| `formants.f3_median` | 296 | +0.00 | +0.00 | 0.00 |
| `formants.f4_median` | 296 | +0.00 | +0.00 | 0.00 |
| `formants.formant_ceiling_hz` | 296 | +0.00 | +0.00 | 0.00 |
| `formants.formant_dispersion_hz` | 296 | +0.00 | +0.00 | 0.00 |
| `formants.per_vowel.aggregate.f1_median` | 296 | +0.00 | +0.00 | 0.00 |
| `formants.per_vowel.aggregate.f2_median` | 296 | +0.00 | +0.00 | 0.00 |
| `formants.per_vowel.aggregate.f3_median` | 296 | +0.00 | +0.00 | 0.00 |
| `formants.vtl_cm` | 296 | +0.00 | +0.00 | 0.00 |
| `harmonicity.mean_hnr_db` | 296 | +0.00 | +0.00 | 0.00 |
| `intensity.mean_db` | 296 | +0.00 | +0.00 | 0.00 |
| `pitch.max` | 296 | +0.00 | +0.00 | 0.00 |
| `pitch.mean` | 296 | +0.00 | +0.00 | 0.00 |
| `pitch.median` | 296 | +0.00 | +0.00 | 0.00 |
| `pitch.min` | 296 | +0.00 | +0.00 | 0.00 |
| `pitch.percentage_voiced` | 296 | +0.00 | +0.00 | 0.00 |
| `pitch.range` | 296 | -70.96 | -67.60 | 197.00 |
| `pitch.std_dev` | 296 | +0.00 | +0.00 | 0.00 |
| `pitch.std_dev_semitones` | 296 | +0.00 | +0.00 | 0.00 |
| `sibilants.center_of_gravity_hz` | 283 | +0.00 | +0.00 | 0.00 |
| `sibilants.kurtosis` | 283 | +0.00 | +0.00 | 0.00 |
| `sibilants.skewness` | 283 | +0.00 | +0.00 | 0.00 |
| `sibilants.spread_hz` | 283 | +0.00 | +0.00 | 0.00 |
| `voice_quality.alpha_ratio_db` | 296 | +0.00 | +0.00 | 0.00 |
| `voice_quality.corrected_h1_h2_db` | 296 | +0.00 | +0.00 | 0.00 |
| `voice_quality.cpps_db` | 296 | -0.00 | +0.00 | 0.01 |
| `voice_quality.h1_a3_db` | 296 | +0.00 | +0.00 | 0.00 |
| `voice_quality.hammarberg_index_db` | 296 | +0.00 | +0.00 | 0.00 |
| `voice_quality.jitter_local_percent` | 296 | +0.00 | +0.00 | 0.00 |
| `voice_quality.raw_h1_h2_db` | 296 | +0.00 | +0.00 | 0.00 |
| `voice_quality.shimmer_local_percent` | 296 | +0.00 | +0.00 | 0.00 |
| `voice_quality.spectral_slope_db_per_oct` | 296 | +0.00 | +0.00 | 0.00 |

## Classification flips

_None._
