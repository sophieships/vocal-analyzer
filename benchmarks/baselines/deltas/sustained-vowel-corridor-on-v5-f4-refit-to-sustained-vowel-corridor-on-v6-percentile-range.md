# Baseline delta: `sustained-vowel-corridor-on-v5-f4-refit` → `sustained-vowel-corridor-on-v6-percentile-range`

Pitch range now measures the span from the 5th to the 95th percentile of voiced frames. This reduces sensitivity to isolated frames and small shifts in the adaptive Praat frame grid (#59).

Run `20261202T215031Z-75f3e50c` used `make bench-compare SUITE=sustained-vowel CORRIDOR=on` on macOS arm64 on 2026-12-02 (UTC), from commit `75f3e50c3f4c3208cfd2bc11ac5b0d5b9d87d301`.

- Entries in common: 10
- Entries only in `sustained-vowel-corridor-on-v5-f4-refit`: 0
- Entries only in `sustained-vowel-corridor-on-v6-percentile-range`: 0

## Metric shifts

| Metric | Count | Mean Δ | Median Δ | Max \|Δ\| |
|---|---|---|---|---|
| `formants.f1_median` | 10 | +0.00 | +0.00 | 0.00 |
| `formants.f2_median` | 10 | +0.00 | +0.00 | 0.00 |
| `formants.f3_median` | 10 | +0.00 | +0.00 | 0.00 |
| `formants.f4_median` | 10 | +0.00 | +0.00 | 0.00 |
| `formants.formant_ceiling_hz` | 10 | +0.00 | +0.00 | 0.00 |
| `formants.formant_dispersion_hz` | 10 | +0.00 | +0.00 | 0.00 |
| `formants.per_vowel.aggregate.f1_median` | 10 | +0.00 | +0.00 | 0.00 |
| `formants.per_vowel.aggregate.f2_median` | 10 | +0.00 | +0.00 | 0.00 |
| `formants.per_vowel.aggregate.f3_median` | 10 | +0.00 | +0.00 | 0.00 |
| `formants.vtl_cm` | 10 | +0.00 | +0.00 | 0.00 |
| `harmonicity.mean_hnr_db` | 10 | +0.00 | +0.00 | 0.00 |
| `intensity.mean_db` | 10 | +0.00 | +0.00 | 0.00 |
| `pitch.max` | 10 | +0.00 | +0.00 | 0.00 |
| `pitch.mean` | 10 | +0.00 | +0.00 | 0.00 |
| `pitch.median` | 10 | +0.00 | +0.00 | 0.00 |
| `pitch.min` | 10 | +0.00 | +0.00 | 0.00 |
| `pitch.percentage_voiced` | 10 | +0.00 | +0.00 | 0.00 |
| `pitch.range` | 10 | -20.57 | -20.05 | 39.10 |
| `pitch.std_dev` | 10 | +0.00 | +0.00 | 0.00 |
| `pitch.std_dev_semitones` | 10 | +0.00 | +0.00 | 0.00 |
| `voice_quality.alpha_ratio_db` | 10 | +0.00 | +0.00 | 0.00 |
| `voice_quality.corrected_h1_h2_db` | 10 | +0.00 | +0.00 | 0.00 |
| `voice_quality.cpps_db` | 10 | +0.00 | +0.00 | 0.00 |
| `voice_quality.h1_a3_db` | 10 | +0.00 | +0.00 | 0.00 |
| `voice_quality.hammarberg_index_db` | 10 | +0.00 | +0.00 | 0.00 |
| `voice_quality.jitter_local_percent` | 10 | +0.00 | +0.00 | 0.00 |
| `voice_quality.raw_h1_h2_db` | 10 | +0.00 | +0.00 | 0.00 |
| `voice_quality.shimmer_local_percent` | 10 | +0.00 | +0.00 | 0.00 |
| `voice_quality.spectral_slope_db_per_oct` | 10 | +0.00 | +0.00 | 0.00 |

## Classification flips

_None._
