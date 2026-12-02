# Baseline delta: `world-resynth-v1-imposed-f0` → `world-resynth-v2-percentile-range`

Pitch range now measures the span from the 5th to the 95th percentile of voiced frames. This reduces sensitivity to isolated frames and small shifts in the adaptive Praat frame grid (#59).

Run `20261202T214842Z-9e853c44` used `make bench-compare SUITE=world-resynth CORRIDOR=off` on macOS arm64 on 2026-12-02 (UTC), from commit `9e853c44fdb57e1721b513137bb44dc210bde526`.

- Entries in common: 56
- Entries only in `world-resynth-v1-imposed-f0`: 0
- Entries only in `world-resynth-v2-percentile-range`: 0

## Metric shifts

| Metric | Count | Mean Δ | Median Δ | Max \|Δ\| |
|---|---|---|---|---|
| `formants.f1_median` | 56 | +0.00 | +0.00 | 0.00 |
| `formants.f2_median` | 56 | +0.00 | +0.00 | 0.00 |
| `formants.f3_median` | 56 | +0.00 | +0.00 | 0.00 |
| `formants.f4_median` | 56 | +0.00 | +0.00 | 0.00 |
| `formants.formant_ceiling_hz` | 56 | +0.00 | +0.00 | 0.00 |
| `formants.formant_dispersion_hz` | 56 | +0.00 | +0.00 | 0.00 |
| `formants.per_vowel.aggregate.f1_median` | 56 | +0.00 | +0.00 | 0.00 |
| `formants.per_vowel.aggregate.f2_median` | 56 | +0.00 | +0.00 | 0.00 |
| `formants.per_vowel.aggregate.f3_median` | 56 | +0.00 | +0.00 | 0.00 |
| `formants.vtl_cm` | 56 | +0.00 | +0.00 | 0.00 |
| `harmonicity.mean_hnr_db` | 56 | +0.00 | +0.00 | 0.00 |
| `intensity.mean_db` | 56 | +0.00 | +0.00 | 0.00 |
| `pitch.max` | 56 | +0.00 | +0.00 | 0.00 |
| `pitch.mean` | 56 | +0.00 | +0.00 | 0.00 |
| `pitch.median` | 56 | +0.00 | +0.00 | 0.00 |
| `pitch.min` | 56 | +0.00 | +0.00 | 0.00 |
| `pitch.percentage_voiced` | 56 | +0.00 | +0.00 | 0.00 |
| `pitch.range` | 56 | -38.02 | -23.75 | 147.50 |
| `pitch.std_dev` | 56 | +0.00 | +0.00 | 0.00 |
| `pitch.std_dev_semitones` | 56 | +0.00 | +0.00 | 0.00 |
| `sibilants.center_of_gravity_hz` | 40 | +0.00 | +0.00 | 0.00 |
| `sibilants.kurtosis` | 40 | +0.00 | +0.00 | 0.00 |
| `sibilants.skewness` | 40 | +0.00 | +0.00 | 0.00 |
| `sibilants.spread_hz` | 40 | +0.00 | +0.00 | 0.00 |
| `voice_quality.alpha_ratio_db` | 56 | +0.00 | +0.00 | 0.00 |
| `voice_quality.corrected_h1_h2_db` | 56 | +0.00 | +0.00 | 0.00 |
| `voice_quality.cpps_db` | 56 | +0.00 | +0.00 | 0.00 |
| `voice_quality.h1_a3_db` | 56 | +0.00 | +0.00 | 0.00 |
| `voice_quality.hammarberg_index_db` | 56 | +0.00 | +0.00 | 0.00 |
| `voice_quality.jitter_local_percent` | 56 | +0.00 | +0.00 | 0.00 |
| `voice_quality.raw_h1_h2_db` | 56 | +0.00 | +0.00 | 0.00 |
| `voice_quality.shimmer_local_percent` | 56 | +0.00 | +0.00 | 0.00 |
| `voice_quality.spectral_slope_db_per_oct` | 56 | +0.00 | +0.00 | 0.00 |

## Classification flips

_None._
