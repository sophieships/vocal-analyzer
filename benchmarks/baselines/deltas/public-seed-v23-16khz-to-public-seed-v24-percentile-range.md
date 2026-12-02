# Baseline delta: `public-seed-v23-16khz` → `public-seed-v24-percentile-range`

Pitch range now measures the span from the 5th to the 95th percentile of voiced frames. This reduces sensitivity to isolated frames and small shifts in the adaptive Praat frame grid (#59).

Run `20261202T220550Z-9dbe9ee7` used `make bench-compare SUITE=public-seed CORRIDOR=off` on macOS arm64 on 2026-12-02 (UTC), from commit `9dbe9ee7dcf42f2062d8594a2774054a645dbbc4`.

Three pitch classifications move under the 145–175 Hz androgynous band adopted in `69bd71e1`. The three pitch medians are identical. Four existing warnings about pitch variability in emotional deliveries still appear.

- Entries in common: 73
- Entries only in `public-seed-v23-16khz`: 0
- Entries only in `public-seed-v24-percentile-range`: 0

## Metric shifts

| Metric | Count | Mean Δ | Median Δ | Max \|Δ\| |
|---|---|---|---|---|
| `formants.f1_median` | 72 | +0.00 | +0.00 | 0.00 |
| `formants.f2_median` | 72 | +0.00 | +0.00 | 0.00 |
| `formants.f3_median` | 72 | +0.00 | +0.00 | 0.00 |
| `formants.f4_median` | 72 | +0.00 | +0.00 | 0.00 |
| `formants.formant_ceiling_hz` | 72 | +0.00 | +0.00 | 0.00 |
| `formants.formant_dispersion_hz` | 72 | +0.00 | +0.00 | 0.00 |
| `formants.per_vowel.aggregate.f1_median` | 72 | +0.00 | +0.00 | 0.00 |
| `formants.per_vowel.aggregate.f2_median` | 72 | +0.00 | +0.00 | 0.00 |
| `formants.per_vowel.aggregate.f3_median` | 72 | +0.00 | +0.00 | 0.00 |
| `formants.vtl_cm` | 72 | +0.00 | +0.00 | 0.00 |
| `harmonicity.mean_hnr_db` | 73 | +0.00 | +0.00 | 0.00 |
| `intensity.mean_db` | 73 | +0.00 | +0.00 | 0.00 |
| `pitch.max` | 73 | +0.00 | +0.00 | 0.00 |
| `pitch.mean` | 73 | +0.00 | +0.00 | 0.00 |
| `pitch.median` | 73 | +0.00 | +0.00 | 0.00 |
| `pitch.min` | 73 | +0.00 | +0.00 | 0.00 |
| `pitch.percentage_voiced` | 73 | +0.00 | +0.00 | 0.00 |
| `pitch.range` | 73 | -36.12 | -27.40 | 149.70 |
| `pitch.std_dev` | 73 | +0.00 | +0.00 | 0.00 |
| `pitch.std_dev_semitones` | 73 | +0.00 | +0.00 | 0.00 |
| `sibilants.center_of_gravity_hz` | 62 | +0.00 | +0.00 | 0.00 |
| `sibilants.kurtosis` | 62 | +0.00 | +0.00 | 0.00 |
| `sibilants.skewness` | 62 | +0.00 | +0.00 | 0.00 |
| `sibilants.spread_hz` | 62 | +0.00 | +0.00 | 0.00 |
| `voice_quality.alpha_ratio_db` | 72 | +0.00 | +0.00 | 0.00 |
| `voice_quality.corrected_h1_h2_db` | 72 | +0.00 | +0.00 | 0.00 |
| `voice_quality.cpps_db` | 73 | +0.00 | +0.00 | 0.00 |
| `voice_quality.h1_a3_db` | 72 | +0.00 | +0.00 | 0.00 |
| `voice_quality.hammarberg_index_db` | 72 | +0.00 | +0.00 | 0.00 |
| `voice_quality.jitter_local_percent` | 73 | +0.00 | +0.00 | 0.00 |
| `voice_quality.raw_h1_h2_db` | 72 | +0.00 | +0.00 | 0.00 |
| `voice_quality.shimmer_local_percent` | 73 | +0.00 | +0.00 | 0.00 |
| `voice_quality.spectral_slope_db_per_oct` | 73 | +0.00 | +0.00 | 0.00 |

## Classification flips

| entry_id | metric | from | to |
|---|---|---|---|
| `control-boundary-cmu-slt-a0001-170hz` | `pitch` | masculine | androgynous |
| `emov-sam-amused-0001` | `pitch` | masculine | androgynous |
| `ravdess-actor01-angry-low` | `pitch` | masculine | androgynous |
