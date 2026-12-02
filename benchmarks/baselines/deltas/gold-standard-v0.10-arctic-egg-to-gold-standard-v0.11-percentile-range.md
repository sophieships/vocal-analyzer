# Baseline delta: `gold-standard-v0.10-arctic-egg` → `gold-standard-v0.11-percentile-range`

Pitch range now measures the span from the 5th to the 95th percentile of voiced frames. This reduces sensitivity to isolated frames and small shifts in the adaptive Praat frame grid (#59).

Run `20261202T214842Z-9e853c44` used `make bench-gold` on macOS arm64 on 2026-12-02 (UTC), from commit `9e853c44fdb57e1721b513137bb44dc210bde526`.

The independent shimmer comparator still warns on the synthetic breathy and rough vowels, as it did against the previous baseline.

- Entries in common: 79
- Entries only in `gold-standard-v0.10-arctic-egg`: 0
- Entries only in `gold-standard-v0.11-percentile-range`: 0

## Metric shifts

| Metric | Count | Mean Δ | Median Δ | Max \|Δ\| |
|---|---|---|---|---|
| `formants.f1_median` | 79 | +0.00 | +0.00 | 0.00 |
| `formants.f2_median` | 79 | +0.00 | +0.00 | 0.00 |
| `formants.f3_median` | 79 | +0.00 | +0.00 | 0.00 |
| `formants.f4_median` | 79 | +0.00 | +0.00 | 0.00 |
| `formants.formant_ceiling_hz` | 79 | +0.00 | +0.00 | 0.00 |
| `formants.formant_dispersion_hz` | 79 | +0.00 | +0.00 | 0.00 |
| `formants.per_vowel.aggregate.f1_median` | 79 | +0.00 | +0.00 | 0.00 |
| `formants.per_vowel.aggregate.f2_median` | 79 | +0.00 | +0.00 | 0.00 |
| `formants.per_vowel.aggregate.f3_median` | 79 | +0.00 | +0.00 | 0.00 |
| `formants.vtl_cm` | 79 | +0.00 | +0.00 | 0.00 |
| `harmonicity.mean_hnr_db` | 79 | +0.00 | +0.00 | 0.00 |
| `intensity.mean_db` | 79 | +0.00 | +0.00 | 0.00 |
| `pitch.max` | 79 | +0.00 | +0.00 | 0.00 |
| `pitch.mean` | 79 | +0.00 | +0.00 | 0.00 |
| `pitch.median` | 79 | +0.00 | +0.00 | 0.00 |
| `pitch.min` | 79 | +0.00 | +0.00 | 0.00 |
| `pitch.percentage_voiced` | 79 | +0.00 | +0.00 | 0.00 |
| `pitch.range` | 79 | -26.25 | -22.20 | 114.80 |
| `pitch.std_dev` | 79 | +0.00 | +0.00 | 0.00 |
| `pitch.std_dev_semitones` | 79 | +0.00 | +0.00 | 0.00 |
| `sibilants.center_of_gravity_hz` | 52 | +0.00 | +0.00 | 0.00 |
| `sibilants.kurtosis` | 52 | +0.00 | +0.00 | 0.00 |
| `sibilants.skewness` | 52 | +0.00 | +0.00 | 0.00 |
| `sibilants.spread_hz` | 52 | +0.00 | +0.00 | 0.00 |
| `voice_quality.alpha_ratio_db` | 79 | +0.00 | +0.00 | 0.00 |
| `voice_quality.corrected_h1_h2_db` | 79 | +0.00 | +0.00 | 0.00 |
| `voice_quality.cpps_db` | 79 | +0.00 | +0.00 | 0.00 |
| `voice_quality.h1_a3_db` | 79 | +0.00 | +0.00 | 0.00 |
| `voice_quality.hammarberg_index_db` | 79 | +0.00 | +0.00 | 0.00 |
| `voice_quality.jitter_local_percent` | 79 | +0.00 | +0.00 | 0.00 |
| `voice_quality.raw_h1_h2_db` | 79 | +0.00 | +0.00 | 0.00 |
| `voice_quality.shimmer_local_percent` | 79 | +0.00 | +0.00 | 0.00 |
| `voice_quality.spectral_slope_db_per_oct` | 79 | +0.00 | +0.00 | 0.00 |

## Classification flips

_None._
