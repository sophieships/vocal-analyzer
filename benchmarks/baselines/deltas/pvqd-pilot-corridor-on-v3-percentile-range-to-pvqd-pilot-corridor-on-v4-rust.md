# Baseline delta: `pvqd-pilot-corridor-on-v3-percentile-range` → `pvqd-pilot-corridor-on-v4-rust`

- Entries in common: 296
- Entries only in `pvqd-pilot-corridor-on-v3-percentile-range`: 0
- Entries only in `pvqd-pilot-corridor-on-v4-rust`: 0

## Metric shifts

| Metric | Count | Mean Δ | Median Δ | Max \|Δ\| |
|---|---|---|---|---|
| `formants.f1_median` | 294 | +3.35 | -0.65 | 593.40 |
| `formants.f2_median` | 294 | -15.52 | -1.90 | 938.30 |
| `formants.f3_median` | 294 | -20.69 | -3.10 | 1144.90 |
| `formants.f4_median` | 294 | -38.60 | -5.70 | 1512.40 |
| `formants.formant_ceiling_hz` | 294 | -79.08 | +0.00 | 2000.00 |
| `formants.formant_dispersion_hz` | 294 | -13.10 | -2.30 | 382.00 |
| `formants.per_vowel.aggregate.f1_median` | 294 | +1.93 | +0.90 | 368.40 |
| `formants.per_vowel.aggregate.f2_median` | 294 | -21.12 | -6.55 | 969.90 |
| `formants.per_vowel.aggregate.f3_median` | 294 | -26.33 | -3.10 | 1102.30 |
| `formants.vtl_cm` | 294 | +0.19 | +0.03 | 5.43 |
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
| `voice_quality.corrected_h1_h2_db` | 294 | -0.02 | -0.08 | 41.87 |
| `voice_quality.cpps_db` | 296 | +0.00 | +0.00 | 0.00 |
| `voice_quality.h1_a3_db` | 294 | -0.09 | -0.21 | 21.69 |
| `voice_quality.hammarberg_index_db` | 296 | +0.00 | +0.00 | 0.01 |
| `voice_quality.jitter_local_percent` | 294 | -0.03 | +0.03 | 2.00 |
| `voice_quality.raw_h1_h2_db` | 294 | +0.18 | +0.00 | 35.62 |
| `voice_quality.shimmer_local_percent` | 294 | -0.32 | +0.04 | 7.61 |
| `voice_quality.spectral_slope_db_per_oct` | 296 | +0.00 | +0.00 | 0.01 |

## Classification flips

| entry_id | metric | from | to |
|---|---|---|---|
| `pvqd-bl02-enss` | `formant_dispersion` | androgynous | masculine |
| `pvqd-bl03-enss` | `pitch` | masculine | androgynous |
| `pvqd-bl06-enss` | `formant_dispersion` | androgynous | masculine |
| `pvqd-bl06-enss` | `pitch` | androgynous | feminine |
| `pvqd-bl12-enss` | `pitch` | androgynous | masculine |
| `pvqd-bl13-enss` | `formant_dispersion` | feminine | masculine |
| `pvqd-bl16-enss` | `formant_dispersion` | feminine | masculine |
| `pvqd-bl20-enss` | `formant_dispersion` | feminine | masculine |
| `pvqd-la1001-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-la1002-enss` | `formant_dispersion` | feminine | masculine |
| `pvqd-la7003-enss` | `pitch` | androgynous | feminine |
| `pvqd-la7009-enss` | `formant_dispersion` | androgynous | feminine |
| `pvqd-la8001-enss` | `formant_dispersion` | androgynous | feminine |
| `pvqd-la9008-enss` | `formant_dispersion` | masculine | androgynous |
| `pvqd-la9017-enss` | `formant_dispersion` | androgynous | masculine |
| `pvqd-la9020-enss` | `formant_dispersion` | feminine | masculine |
| `pvqd-la9024-enss` | `formant_dispersion` | androgynous | feminine |
| `pvqd-nyu1002-enss` | `formant_dispersion` | masculine | androgynous |
| `pvqd-nyu1005-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-nyu1008-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-nyu1012-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-nyu1016-enss` | `formant_dispersion` | androgynous | masculine |
| `pvqd-nyu1016-enss` | `pitch` | masculine | androgynous |
| `pvqd-nyu1019-enss` | `formant_dispersion` | androgynous | masculine |
| `pvqd-nyu1022-enss` | `formant_dispersion` | masculine | feminine |
| `pvqd-pt006-enss` | `formant_dispersion` | androgynous | feminine |
| `pvqd-pt008-enss` | `formant_dispersion` | androgynous | <absent> |
| `pvqd-pt008-enss` | `pitch` | feminine | <absent> |
| `pvqd-pt018-enss` | `formant_dispersion` | masculine | androgynous |
| `pvqd-pt025-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-pt028-enss` | `formant_dispersion` | masculine | androgynous |
| `pvqd-pt032-enss` | `formant_dispersion` | feminine | masculine |
| `pvqd-pt040-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-pt042-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-pt046-enss` | `formant_dispersion` | androgynous | masculine |
| `pvqd-pt047-enss` | `formant_dispersion` | feminine | masculine |
| `pvqd-pt050-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-pt053-enss` | `pitch` | androgynous | masculine |
| `pvqd-pt054-enss` | `formant_dispersion` | androgynous | feminine |
| `pvqd-pt057-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-pt069-enss` | `formant_dispersion` | masculine | androgynous |
| `pvqd-pt071-enss` | `formant_dispersion` | androgynous | masculine |
| `pvqd-pt078-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-pt082-enss` | `formant_dispersion` | androgynous | masculine |
| `pvqd-pt086-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-pt086-enss` | `pitch` | androgynous | feminine |
| `pvqd-pt089-enss` | `formant_dispersion` | androgynous | masculine |
| `pvqd-pt103-enss` | `pitch` | feminine | androgynous |
| `pvqd-pt104-enss` | `pitch` | androgynous | masculine |
| `pvqd-pt117-enss` | `formant_dispersion` | androgynous | feminine |
| `pvqd-pt118-enss` | `formant_dispersion` | masculine | <absent> |
| `pvqd-pt118-enss` | `pitch` | feminine | <absent> |
| `pvqd-pt119-enss` | `formant_dispersion` | feminine | masculine |
| `pvqd-pt122-enss` | `pitch` | masculine | androgynous |
| `pvqd-pt123-enss` | `formant_dispersion` | masculine | feminine |
| `pvqd-pt123-enss` | `pitch` | masculine | androgynous |
| `pvqd-pt124-enss` | `formant_dispersion` | androgynous | feminine |
| `pvqd-sj2001-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-sj2014-enss` | `pitch` | masculine | feminine |
