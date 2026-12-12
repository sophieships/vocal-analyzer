# Baseline delta: `pvqd-pilot-v0.6-percentile-range` → `pvqd-pilot-v0.7-rust`

- Entries in common: 296
- Entries only in `pvqd-pilot-v0.6-percentile-range`: 0
- Entries only in `pvqd-pilot-v0.7-rust`: 0

## Metric shifts

| Metric | Count | Mean Δ | Median Δ | Max \|Δ\| |
|---|---|---|---|---|
| `formants.f1_median` | 294 | -0.62 | +0.20 | 152.30 |
| `formants.f2_median` | 294 | +8.59 | +4.80 | 319.90 |
| `formants.f3_median` | 294 | +0.57 | +0.70 | 232.20 |
| `formants.f4_median` | 294 | +0.48 | -1.80 | 277.20 |
| `formants.formant_ceiling_hz` | 294 | +5.95 | +0.00 | 500.00 |
| `formants.formant_dispersion_hz` | 294 | -0.47 | -1.25 | 70.90 |
| `formants.per_vowel.aggregate.f1_median` | 294 | -3.73 | -0.30 | 199.20 |
| `formants.per_vowel.aggregate.f2_median` | 294 | +3.65 | -1.80 | 636.60 |
| `formants.per_vowel.aggregate.f3_median` | 294 | -0.08 | +0.00 | 205.20 |
| `formants.vtl_cm` | 294 | +0.01 | +0.02 | 0.81 |
| `harmonicity.mean_hnr_db` | 296 | -0.09 | +0.00 | 3.10 |
| `intensity.mean_db` | 296 | -0.00 | +0.00 | 2.65 |
| `pitch.max` | 296 | -17.40 | -1.65 | 696.60 |
| `pitch.mean` | 296 | -3.27 | +0.00 | 443.30 |
| `pitch.median` | 296 | -1.98 | +0.00 | 405.10 |
| `pitch.min` | 296 | +2.08 | +1.10 | 343.80 |
| `pitch.percentage_voiced` | 296 | +0.00 | +0.01 | 0.24 |
| `pitch.range` | 296 | -7.71 | -0.50 | 529.20 |
| `pitch.std_dev` | 296 | -2.77 | -0.10 | 224.80 |
| `pitch.std_dev_semitones` | 294 | -0.18 | -0.01 | 12.62 |
| `sibilants.center_of_gravity_hz` | 281 | -6.01 | +0.00 | 271.10 |
| `sibilants.kurtosis` | 281 | -0.04 | +0.00 | 4.17 |
| `sibilants.skewness` | 281 | +0.01 | +0.00 | 0.92 |
| `sibilants.spread_hz` | 281 | -1.82 | +0.00 | 332.00 |
| `voice_quality.alpha_ratio_db` | 296 | -0.00 | +0.00 | 0.01 |
| `voice_quality.corrected_h1_h2_db` | 294 | +0.07 | -0.09 | 42.46 |
| `voice_quality.cpps_db` | 296 | +0.00 | +0.00 | 0.00 |
| `voice_quality.h1_a3_db` | 294 | -0.07 | -0.02 | 20.57 |
| `voice_quality.hammarberg_index_db` | 296 | +0.00 | +0.00 | 0.01 |
| `voice_quality.jitter_local_percent` | 294 | -0.03 | +0.03 | 2.00 |
| `voice_quality.raw_h1_h2_db` | 294 | +0.18 | +0.00 | 35.62 |
| `voice_quality.shimmer_local_percent` | 294 | -0.04 | +0.23 | 6.68 |
| `voice_quality.spectral_slope_db_per_oct` | 296 | +0.00 | +0.00 | 0.01 |

## Classification flips

| entry_id | metric | from | to |
|---|---|---|---|
| `pvqd-bl02-enss` | `formant_dispersion` | masculine | androgynous |
| `pvqd-bl03-enss` | `pitch` | masculine | androgynous |
| `pvqd-bl06-enss` | `pitch` | androgynous | feminine |
| `pvqd-bl12-enss` | `formant_dispersion` | androgynous | masculine |
| `pvqd-bl12-enss` | `pitch` | androgynous | masculine |
| `pvqd-la5003-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-la7003-enss` | `pitch` | androgynous | feminine |
| `pvqd-nyu1009-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-nyu1016-enss` | `pitch` | masculine | androgynous |
| `pvqd-nyu1019-enss` | `formant_dispersion` | androgynous | masculine |
| `pvqd-pt006-enss` | `formant_dispersion` | androgynous | feminine |
| `pvqd-pt008-enss` | `formant_dispersion` | androgynous | <absent> |
| `pvqd-pt008-enss` | `pitch` | feminine | <absent> |
| `pvqd-pt052-enss` | `formant_dispersion` | androgynous | feminine |
| `pvqd-pt053-enss` | `pitch` | androgynous | masculine |
| `pvqd-pt054-enss` | `formant_dispersion` | androgynous | feminine |
| `pvqd-pt086-enss` | `pitch` | androgynous | feminine |
| `pvqd-pt103-enss` | `pitch` | feminine | androgynous |
| `pvqd-pt104-enss` | `pitch` | androgynous | masculine |
| `pvqd-pt111-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-pt118-enss` | `formant_dispersion` | masculine | <absent> |
| `pvqd-pt118-enss` | `pitch` | feminine | <absent> |
| `pvqd-pt120-enss` | `formant_dispersion` | masculine | androgynous |
| `pvqd-pt122-enss` | `formant_dispersion` | masculine | androgynous |
| `pvqd-pt122-enss` | `pitch` | masculine | androgynous |
| `pvqd-pt123-enss` | `formant_dispersion` | androgynous | feminine |
| `pvqd-pt123-enss` | `pitch` | masculine | androgynous |
| `pvqd-pt130-enss` | `formant_dispersion` | androgynous | feminine |
| `pvqd-sj2014-enss` | `formant_dispersion` | androgynous | feminine |
| `pvqd-sj2014-enss` | `pitch` | masculine | feminine |
