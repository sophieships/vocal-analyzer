# Baseline delta: `pvqd-rated-v0.3-sibilant-flatness` → `pvqd-rated-v0.4-16khz`

- Entries in common: 296
- Entries only in `pvqd-rated-v0.3-sibilant-flatness`: 0
- Entries only in `pvqd-rated-v0.4-16khz`: 0

## 16 kHz analysis rate

`pvqd-rated-v0.3-sibilant-flatness` was analysed from 44.1 kHz 16-bit normalized WAVs with preprocessing off. `pvqd-rated-v0.4-16khz` comes from a fresh `--subset all` run at `69821b19` on this Mac (macOS arm64) with the corpus normalized to 16 kHz 32-bit PCM by production's `preprocess_audio` and analysed with preprocessing on, as production does (decision 3 of the 2026-10-24 architecture design). No analyzer code changed; every delta below comes from the input rate and the normalization.

Entries in common: 296. Values compared per family (one value per entry and metric), the largest absolute shift, and the values outside the comparison tolerance:

**Runs** — Baseline comparison from `benchmarks.run` (`pvqd-pilot`), 2026-10-14 at `aafb4ef04` → 2026-10-24 at `69821b198`.

| Family | Values | Max \|Δ\| | At | Outside tolerance |
|---|---|---|---|---|
| Pitch | 2368 | 43.30 | `pvqd-pt097-enss` `pitch.max` | 44 |
| Formants (F1-F4, ceiling, per-vowel) | 2368 | 265.70 | `pvqd-pt025-enss` `formants.per_vowel.aggregate.f2_median` | 4 |
| Dispersion | 296 | 35.50 | `pvqd-pt008-enss` `formants.formant_dispersion_hz` | 0 |
| VTL | 296 | 0.48 | `pvqd-pt008-enss` `formants.vtl_cm` | 1 |
| CPPS | 296 | 0.03 | `pvqd-pt034-enss` `voice_quality.cpps_db` | 0 |
| HNR | 296 | 2.30 | `pvqd-la5003-enss` `harmonicity.mean_hnr_db` | 3 |
| Harmonic (H1-H2 raw/corrected, H1*-A3*, tilt) | 1184 | 5.66 | `pvqd-pt015-enss` `voice_quality.h1_a3_db` | 47 |
| Jitter, shimmer | 592 | 1.61 | `pvqd-pt118-enss` `voice_quality.shimmer_local_percent` | 0 |
| Intensity | 296 | 8.53 | `pvqd-sj5021-enss` `intensity.mean_db` | 88 |
| Sibilant moments | 1132 | 1411.10 | `pvqd-pt013-enss` `sibilants.center_of_gravity_hz` | 15 |
| Alpha ratio, Hammarberg, spectral slope (no tolerance) | 888 | 0.01 | `pvqd-bl04-enss` `voice_quality.hammarberg_index_db` | 0 |

Harmonic metrics (raw and corrected H1-H2, H1*-A3*): 808 of 888 values (91.0%) move by less than 1.0 dB. Mean shift: `raw_h1_h2_db` -0.04 dB (median -0.03), `corrected_h1_h2_db` -0.04 dB (median -0.00), `h1_a3_db` -0.04 dB (median +0.03); local jitter -0.002 points.

### Values outside tolerance

**Runs** — Baseline comparison from `benchmarks.run` (`pvqd-pilot`), 2026-10-14 at `aafb4ef04` → 2026-10-24 at `69821b198`.

| Entry | Metric | Before | After | Δ | Allowed | Cause |
|---|---|---|---|---|---|---|
| `pvqd-bl13-enss` | `pitch.max` | 229.60 | 245.50 | +15.90 | 8.00 | 1 |
| `pvqd-bl13-enss` | `pitch.range` | 107.40 | 123.20 | +15.80 | 8.00 | 1 |
| `pvqd-bl16-enss` | `pitch.max` | 320.80 | 284.60 | -36.20 | 9.62 | 1 |
| `pvqd-bl16-enss` | `pitch.range` | 160.20 | 124.00 | -36.20 | 8.01 | 1 |
| `pvqd-la8002-enss` | `pitch.max` | 200.50 | 172.20 | -28.30 | 8.00 | 1 |
| `pvqd-la8002-enss` | `pitch.range` | 106.10 | 77.50 | -28.60 | 8.00 | 1 |
| `pvqd-la9025-enss` | `pitch.max` | 304.60 | 332.80 | +28.20 | 9.14 | 1 |
| `pvqd-la9025-enss` | `pitch.range` | 151.80 | 183.90 | +32.10 | 8.00 | 1 |
| `pvqd-pt001-enss` | `pitch.max` | 278.20 | 294.20 | +16.00 | 8.35 | 1 |
| `pvqd-pt001-enss` | `pitch.range` | 153.60 | 169.40 | +15.80 | 8.00 | 1 |
| `pvqd-pt008-enss` | `pitch.min` | 332.70 | 318.90 | -13.80 | 9.98 | 1 |
| `pvqd-pt015-enss` | `pitch.mean` | 434.30 | 420.90 | -13.40 | 5.00 | 2 |
| `pvqd-pt015-enss` | `pitch.median` | 428.90 | 420.50 | -8.40 | 5.00 | 2 |
| `pvqd-pt019-enss` | `pitch.max` | 601.00 | 579.50 | -21.50 | 18.03 | 1 |
| `pvqd-pt019-enss` | `pitch.min` | 218.40 | 209.40 | -9.00 | 8.00 | 1 |
| `pvqd-pt022-enss` | `pitch.max` | 243.20 | 254.20 | +11.00 | 8.00 | 1 |
| `pvqd-pt022-enss` | `pitch.range` | 118.90 | 131.60 | +12.70 | 8.00 | 1 |
| `pvqd-pt046-enss` | `pitch.max` | 257.20 | 245.30 | -11.90 | 8.00 | 1 |
| `pvqd-pt046-enss` | `pitch.range` | 143.40 | 134.20 | -9.20 | 8.00 | 1 |
| `pvqd-pt048-enss` | `pitch.max` | 132.50 | 102.10 | -30.40 | 8.00 | 1 |
| `pvqd-pt048-enss` | `pitch.range` | 69.20 | 38.60 | -30.60 | 8.00 | 1 |
| `pvqd-pt049-enss` | `pitch.max` | 192.90 | 206.60 | +13.70 | 8.00 | 1 |
| `pvqd-pt049-enss` | `pitch.range` | 130.90 | 145.00 | +14.10 | 8.00 | 1 |
| `pvqd-pt075-enss` | `pitch.max` | 343.20 | 357.80 | +14.60 | 10.30 | 1 |
| `pvqd-pt075-enss` | `pitch.range` | 168.20 | 182.80 | +14.60 | 8.41 | 1 |
| `pvqd-pt079-enss` | `pitch.max` | 285.40 | 266.90 | -18.50 | 8.56 | 1 |
| `pvqd-pt079-enss` | `pitch.range` | 214.90 | 196.40 | -18.50 | 10.75 | 1 |
| `pvqd-pt097-enss` | `pitch.max` | 698.50 | 655.20 | -43.30 | 20.95 | 1 |
| `pvqd-pt097-enss` | `pitch.mean` | 324.10 | 312.50 | -11.60 | 5.00 | 2 |
| `pvqd-pt097-enss` | `pitch.range` | 503.40 | 460.90 | -42.50 | 25.17 | 1 |
| `pvqd-pt097-enss` | `pitch.std_dev` | 128.80 | 105.30 | -23.50 | 6.44 | 1 |
| `pvqd-pt097-enss` | `pitch.std_dev_semitones` | 5.73 | 4.98 | -0.75 | 0.57 | 1 |
| `pvqd-pt118-enss` | `pitch.min` | 367.00 | 343.80 | -23.20 | 11.01 | 1 |
| `pvqd-pt118-enss` | `pitch.range` | 322.70 | 352.80 | +30.10 | 16.14 | 1 |
| `pvqd-pt118-enss` | `pitch.std_dev` | 84.10 | 90.80 | +6.70 | 5.00 | 1 |
| `pvqd-pt124-enss` | `pitch.range` | 154.80 | 162.90 | +8.10 | 8.00 | 1 |
| `pvqd-sj30008-enss` | `pitch.max` | 292.60 | 301.60 | +9.00 | 8.78 | 1 |
| `pvqd-sj30008-enss` | `pitch.range` | 143.60 | 153.10 | +9.50 | 8.00 | 1 |
| `pvqd-sj4001-enss` | `pitch.range` | 163.70 | 155.00 | -8.70 | 8.19 | 1 |
| `pvqd-sj5006-enss` | `pitch.max` | 168.40 | 159.10 | -9.30 | 8.00 | 1 |
| `pvqd-sj5006-enss` | `pitch.range` | 88.40 | 79.10 | -9.30 | 8.00 | 1 |
| `pvqd-sj5015-enss` | `pitch.range` | 44.20 | 52.30 | +8.10 | 8.00 | 1 |
| `pvqd-sj6008-enss` | `pitch.max` | 274.40 | 265.60 | -8.80 | 8.23 | 1 |
| `pvqd-sj6008-enss` | `pitch.range` | 128.10 | 119.30 | -8.80 | 8.00 | 1 |
| `pvqd-pt008-enss` | `formants.f2_median` | 1964.20 | 1793.50 | -170.70 | 120.00 | 3 |
| `pvqd-pt025-enss` | `formants.per_vowel.aggregate.f1_median` | 593.60 | 504.60 | -89.00 | 80.00 | 4 |
| `pvqd-pt025-enss` | `formants.per_vowel.aggregate.f2_median` | 2077.30 | 2343.00 | +265.70 | 120.00 | 4 |
| `pvqd-pt103-enss` | `formants.per_vowel.aggregate.f2_median` | 2223.00 | 2372.90 | +149.90 | 120.00 | 4 |
| `pvqd-pt008-enss` | `formants.vtl_cm` | 15.54 | 15.06 | -0.48 | 0.47 | 3 |
| `pvqd-la5003-enss` | `harmonicity.mean_hnr_db` | 17.30 | 19.60 | +2.30 | 2.00 | 5 |
| `pvqd-la9016-enss` | `harmonicity.mean_hnr_db` | 23.00 | 25.10 | +2.10 | 2.00 | 5 |
| `pvqd-pt085-enss` | `harmonicity.mean_hnr_db` | 8.10 | 6.00 | -2.10 | 2.00 | 5 |
| `pvqd-bl07-enss` | `voice_quality.h1_a3_db` | 9.94 | 8.85 | -1.09 | 1.00 | 5 |
| `pvqd-la9019-enss` | `voice_quality.h1_a3_db` | 9.77 | 10.84 | +1.07 | 1.00 | 5 |
| `pvqd-nyu1002-enss` | `voice_quality.corrected_h1_h2_db` | 6.50 | 5.19 | -1.31 | 1.00 | 5 |
| `pvqd-nyu1002-enss` | `voice_quality.raw_h1_h2_db` | 12.12 | 10.77 | -1.35 | 1.21 | 5 |
| `pvqd-nyu1007-enss` | `voice_quality.corrected_h1_h2_db` | 12.42 | 13.70 | +1.28 | 1.24 | 5 |
| `pvqd-nyu1007-enss` | `voice_quality.raw_h1_h2_db` | 8.17 | 9.47 | +1.30 | 1.00 | 5 |
| `pvqd-nyu1013-enss` | `voice_quality.corrected_h1_h2_db` | 8.87 | 9.99 | +1.12 | 1.00 | 5 |
| `pvqd-nyu1013-enss` | `voice_quality.h1_a3_db` | 13.41 | 14.92 | +1.51 | 1.34 | 5 |
| `pvqd-nyu1013-enss` | `voice_quality.raw_h1_h2_db` | 6.13 | 7.26 | +1.13 | 1.00 | 5 |
| `pvqd-pt002-enss` | `voice_quality.corrected_h1_h2_db` | 7.39 | 8.42 | +1.03 | 1.00 | 5 |
| `pvqd-pt002-enss` | `voice_quality.raw_h1_h2_db` | 4.07 | 5.10 | +1.03 | 1.00 | 5 |
| `pvqd-pt008-enss` | `voice_quality.h1_a3_db` | -3.05 | -5.86 | -2.81 | 1.00 | 5 |
| `pvqd-pt011-enss` | `voice_quality.corrected_h1_h2_db` | 9.35 | 10.55 | +1.20 | 1.00 | 5 |
| `pvqd-pt011-enss` | `voice_quality.raw_h1_h2_db` | 5.38 | 6.41 | +1.03 | 1.00 | 5 |
| `pvqd-pt015-enss` | `voice_quality.corrected_h1_h2_db` | 0.06 | 1.47 | +1.41 | 1.00 | 5 |
| `pvqd-pt015-enss` | `voice_quality.h1_a3_db` | -6.66 | -12.32 | -5.66 | 1.00 | 5 |
| `pvqd-pt043-enss` | `voice_quality.raw_h1_h2_db` | 8.71 | 9.73 | +1.02 | 1.00 | 5 |
| `pvqd-pt047-enss` | `voice_quality.h1_a3_db` | 8.91 | 10.64 | +1.73 | 1.00 | 5 |
| `pvqd-pt049-enss` | `voice_quality.corrected_h1_h2_db` | 9.52 | 8.15 | -1.37 | 1.00 | 5 |
| `pvqd-pt049-enss` | `voice_quality.raw_h1_h2_db` | 6.44 | 5.05 | -1.39 | 1.00 | 5 |
| `pvqd-pt057-enss` | `voice_quality.corrected_h1_h2_db` | 13.66 | 12.22 | -1.44 | 1.37 | 5 |
| `pvqd-pt057-enss` | `voice_quality.raw_h1_h2_db` | 12.10 | 10.67 | -1.43 | 1.21 | 5 |
| `pvqd-pt061-enss` | `voice_quality.corrected_h1_h2_db` | 11.58 | 12.83 | +1.25 | 1.16 | 5 |
| `pvqd-pt061-enss` | `voice_quality.h1_a3_db` | 14.21 | 16.25 | +2.04 | 1.42 | 5 |
| `pvqd-pt061-enss` | `voice_quality.raw_h1_h2_db` | 10.21 | 11.47 | +1.26 | 1.02 | 5 |
| `pvqd-pt062-enss` | `voice_quality.corrected_h1_h2_db` | 6.42 | 3.99 | -2.43 | 1.00 | 5 |
| `pvqd-pt062-enss` | `voice_quality.raw_h1_h2_db` | 3.21 | 0.81 | -2.40 | 1.00 | 5 |
| `pvqd-pt077-enss` | `voice_quality.corrected_h1_h2_db` | 12.81 | 14.22 | +1.41 | 1.28 | 5 |
| `pvqd-pt077-enss` | `voice_quality.raw_h1_h2_db` | 7.88 | 9.22 | +1.34 | 1.00 | 5 |
| `pvqd-pt079-enss` | `voice_quality.corrected_h1_h2_db` | 10.37 | 11.58 | +1.21 | 1.04 | 5 |
| `pvqd-pt084-enss` | `voice_quality.h1_a3_db` | 8.08 | 6.84 | -1.24 | 1.00 | 5 |
| `pvqd-pt086-enss` | `voice_quality.h1_a3_db` | 14.21 | 12.04 | -2.17 | 1.42 | 5 |
| `pvqd-pt087-enss` | `voice_quality.h1_a3_db` | 8.51 | 9.78 | +1.27 | 1.00 | 5 |
| `pvqd-pt088-enss` | `voice_quality.corrected_h1_h2_db` | 8.86 | 7.59 | -1.27 | 1.00 | 5 |
| `pvqd-pt088-enss` | `voice_quality.raw_h1_h2_db` | 8.20 | 6.92 | -1.28 | 1.00 | 5 |
| `pvqd-pt090-enss` | `voice_quality.corrected_h1_h2_db` | 11.52 | 10.36 | -1.16 | 1.15 | 5 |
| `pvqd-pt090-enss` | `voice_quality.raw_h1_h2_db` | 9.10 | 7.93 | -1.17 | 1.00 | 5 |
| `pvqd-pt136-enss` | `voice_quality.h1_a3_db` | 12.13 | 13.40 | +1.27 | 1.21 | 5 |
| `pvqd-pt137-enss` | `voice_quality.corrected_h1_h2_db` | 6.48 | 4.66 | -1.82 | 1.00 | 5 |
| `pvqd-pt137-enss` | `voice_quality.h1_a3_db` | 6.77 | 4.41 | -2.36 | 1.00 | 5 |
| `pvqd-pt137-enss` | `voice_quality.raw_h1_h2_db` | 4.20 | 2.37 | -1.83 | 1.00 | 5 |
| `pvqd-sj5001-enss` | `voice_quality.corrected_h1_h2_db` | 12.81 | 10.94 | -1.87 | 1.28 | 5 |
| `pvqd-sj5001-enss` | `voice_quality.raw_h1_h2_db` | 4.37 | 2.46 | -1.91 | 1.00 | 5 |
| `pvqd-sj5002-enss` | `voice_quality.raw_h1_h2_db` | 6.92 | 8.24 | +1.32 | 1.00 | 5 |
| `pvqd-sj5006-enss` | `voice_quality.h1_a3_db` | 15.85 | 14.16 | -1.69 | 1.58 | 5 |
| `pvqd-sj5007-enss` | `voice_quality.raw_h1_h2_db` | 11.18 | 12.37 | +1.19 | 1.12 | 5 |
| `pvqd-sj5018-enss` | `voice_quality.raw_h1_h2_db` | 5.77 | 6.83 | +1.06 | 1.00 | 5 |
| `pvqd-la9018-enss` | `sibilants.kurtosis` | 10.89 | 9.35 | -1.54 | 1.00 | 6 |
| `pvqd-pt013-enss` | `sibilants.center_of_gravity_hz` | 6938.90 | 5527.80 | -1411.10 | 555.11 | 6 |
| `pvqd-pt013-enss` | `sibilants.skewness` | -1.81 | -1.19 | +0.61 | 0.50 | 6 |
| `pvqd-pt014-enss` | `sibilants.kurtosis` | 3.92 | 2.86 | -1.06 | 1.00 | 6 |
| `pvqd-pt017-enss` | `sibilants.kurtosis` | 4.35 | 5.47 | +1.12 | 1.00 | 6 |
| `pvqd-pt022-enss` | `sibilants.kurtosis` | 6.92 | 10.23 | +3.31 | 1.00 | 6 |
| `pvqd-pt034-enss` | `sibilants.skewness` | -0.84 | -1.41 | -0.57 | 0.50 | 6 |
| `pvqd-pt047-enss` | `sibilants.center_of_gravity_hz` | 5613.40 | 6169.60 | +556.20 | 500.00 | 6 |
| `pvqd-pt058-enss` | `sibilants.kurtosis` | 22.57 | 26.36 | +3.78 | 1.00 | 6 |
| `pvqd-pt074-enss` | `sibilants.center_of_gravity_hz` | 5666.60 | 6227.90 | +561.30 | 500.00 | 6 |
| `pvqd-pt074-enss` | `sibilants.kurtosis` | 4.10 | 7.48 | +3.38 | 1.00 | 6 |
| `pvqd-pt074-enss` | `sibilants.skewness` | -1.17 | -1.84 | -0.68 | 0.50 | 6 |
| `pvqd-pt080-enss` | `sibilants.kurtosis` | 44.66 | 49.59 | +4.93 | 1.00 | 6 |
| `pvqd-pt121-enss` | `sibilants.kurtosis` | 47.36 | 54.76 | +7.40 | 1.00 | 6 |
| `pvqd-pt121-enss` | `sibilants.skewness` | -6.40 | -7.03 | -0.62 | 0.50 | 6 |

`intensity.mean_db` is outside its 3 dB tolerance on 88 entries, from -8.53 to -3.02 dB (cause 7): `bl01` -3.3, `bl02` -6.1, `bl03` -7.5, `bl04` -5.1, `bl06` -3.1, `bl07` -5.2, `bl08` -4.9, `bl17` -4.7, `bl18` -4.2, `bl21` -4.8, `la1001` -4.6, `la1002` -6.9, `la1003` -7.3, `la5003` -3.5, `la9011` -6.3, `la9014` -6.5, `la9015` -5.3, `la9016` -6.7, `la9017` -5.7, `la9018` -5.2, `la9019` -4.8, `la9021` -3.1, `la9026` -7.3, `nyu1002` -5.5, `nyu1003` -6.6, `nyu1004` -3.7, `nyu1006` -4.6, `nyu1007` -5.5, `nyu1012` -3.2, `nyu1019` -3.7, `nyu1025` -4.6, `nyu1026` -4.9, `nyu1028` -7.5, `nyu1029` -4.6, `nyu1030` -6.8, `pt008` -6.3, `pt009` -5.0, `pt010` -4.3, `pt011` -6.0, `pt012` -5.7, `pt013` -6.1, `pt014` -5.8, `pt015` -4.2, `pt016` -5.6, `pt017` -3.5, `pt018` -5.7, `pt019` -5.6, `pt020` -5.4, `pt022` -4.8, `pt023` -4.6, `pt024` -5.0, `pt025` -5.2, `pt026` -4.2, `pt027` -3.3, `pt028` -3.0, `pt029` -3.8, `pt030` -5.4, `pt031` -5.3, `pt032` -3.3, `pt033` -6.5, `pt034` -3.3, `pt043` -4.1, `pt058` -4.0, `pt060` -4.3, `pt074` -4.1, `pt075` -4.5, `pt076` -3.8, `pt078` -3.3, `sj2010` -3.1, `sj2012` -3.4, `sj2015` -5.2, `sj2016` -3.6, `sj4009` -4.4, `sj5001` -4.5, `sj5002` -4.4, `sj5003` -4.5, `sj5004` -5.6, `sj5009` -3.5, `sj5011` -3.0, `sj5012` -7.1, `sj5014` -4.1, `sj5015` -4.7, `sj5016` -7.3, `sj5017` -7.7, `sj5018` -3.8, `sj5019` -6.1, `sj5020` -7.2, `sj5021` -8.5.

Causes:

1. Frame selection: the extreme or spread statistic comes from a few frames whose pitch-candidate path changes on the 16 kHz sample grid; the median stays within tolerance.
2. Octave-ambiguous pathological voice: stretches that the tracker places at one octave or the other change with the sample grid and move the mean.
3. Formant track on a high-F0 or pathological voice: the Burg tracker's resampled input differs (16 kHz in place of 44.1 kHz before its own resample to twice the ceiling), and the median moves between neighbouring candidates.
4. Per-vowel aggregate on few segments: the vowel segments and their frames change with the voicing decisions on the 16 kHz grid, and the aggregate rests on a handful of them.
5. Harmonic peak choice: H1, H2 and A3 are read from the spectrum of the 16 kHz signal; H1*-A3* takes the harmonic nearest F3 and the corrections use F1-F3, so a different peak or a shifted formant moves the value by more than 1 dB on this entry.
6. Sibilant frame selection: sibilant moments come from a few frames chosen by voicing and the 1-8 kHz flatness gate, both of which move with the input chain; the moments of the selected frames shift.
7. Quiet frames: the arithmetic dB mean weights silent frames, whose noise floor was mostly above 8 kHz. On `pvqd-sj5021-enss` the 10th-percentile frame falls from 9.7 to -14.8 dB while the median and 90th-percentile frames move by under 1 dB.

### Classification flips, intensity and the platform exemption

The three `formant_dispersion` flips sit on the androgynous/feminine boundary near
1175 Hz and move by at most 2.3 Hz (allowed 40 Hz): `pvqd-la5003-enss` 1174.5 to 1176.8,
`pvqd-pt006-enss` 1175.1 to 1174.6, `pvqd-pt127-enss` 1174.9 to 1175.4.

Intensity falls on 295 of 296 entries; 88 fall by more than the 3 dB tolerance.

`pvqd-pt085-enss` `pitch.mean` is exempt from comparison (`BASELINE_METRIC_EXEMPTIONS`)
because its pitch differed between macOS and Linux. It reads 261.6 Hz in this macOS bundle,
the value the exemption's comment gives for both macOS and Linux with production preprocessing. The Linux comparison of this bundle runs
in Benchmark Smoke and the weekly PVQD workflow; until it has passed, the exemption stays.

The PVQD perception model `pvqd-perception-v2` was fitted on features from the 44.1 kHz
benchmark configuration. Its predictions are excluded from the comparison
(`voice_quality_perception` in `benchmarks/compare.py`), so this bless does not test them;
refitting the model on 16 kHz features is follow-up work. `pvqd_perception_artifacts` in
`metadata.json` records the current rated manifest and the `pvqd_voice_quality_v2.json`
runtime artifact.

## Metric shifts

**Runs** — `benchmarks.baseline_delta` from `benchmarks.run` (`pvqd-pilot`), 2026-10-14 at `aafb4ef04` → 2026-10-24 at `69821b198`.

| Metric | Count | Mean Δ | Median Δ | Max \|Δ\| |
|---|---|---|---|---|
| `formants.f1_median` | 296 | +0.14 | +0.00 | 11.60 |
| `formants.f2_median` | 296 | +0.38 | +0.20 | 170.70 |
| `formants.f3_median` | 296 | +0.42 | +0.05 | 23.70 |
| `formants.f4_median` | 296 | +0.42 | +0.00 | 61.90 |
| `formants.formant_ceiling_hz` | 296 | +0.00 | +0.00 | 0.00 |
| `formants.formant_dispersion_hz` | 296 | +0.08 | +0.00 | 35.50 |
| `formants.per_vowel.aggregate.f1_median` | 296 | -0.17 | +0.00 | 89.00 |
| `formants.per_vowel.aggregate.f2_median` | 296 | +1.07 | +0.00 | 265.70 |
| `formants.per_vowel.aggregate.f3_median` | 296 | -0.32 | +0.00 | 107.60 |
| `formants.vtl_cm` | 296 | -0.00 | +0.00 | 0.48 |
| `harmonicity.mean_hnr_db` | 296 | +0.31 | +0.20 | 2.30 |
| `intensity.mean_db` | 296 | -2.12 | -1.37 | 8.53 |
| `pitch.max` | 296 | -0.34 | +0.00 | 43.30 |
| `pitch.mean` | 296 | -0.07 | +0.00 | 13.40 |
| `pitch.median` | 296 | -0.02 | +0.00 | 8.40 |
| `pitch.min` | 296 | -0.43 | +0.00 | 23.20 |
| `pitch.percentage_voiced` | 296 | +0.00 | +0.00 | 0.02 |
| `pitch.range` | 296 | +0.10 | +0.10 | 42.50 |
| `pitch.std_dev` | 296 | -0.04 | +0.00 | 23.50 |
| `pitch.std_dev_semitones` | 296 | +0.00 | +0.00 | 0.75 |
| `sibilants.center_of_gravity_hz` | 283 | +3.36 | +0.00 | 1411.10 |
| `sibilants.kurtosis` | 283 | +0.07 | +0.00 | 7.40 |
| `sibilants.skewness` | 283 | -0.00 | +0.00 | 0.68 |
| `sibilants.spread_hz` | 283 | -6.52 | +0.00 | 297.70 |
| `voice_quality.corrected_h1_h2_db` | 296 | -0.04 | -0.00 | 2.43 |
| `voice_quality.cpps_db` | 296 | +0.00 | +0.00 | 0.03 |
| `voice_quality.h1_a3_db` | 296 | -0.04 | +0.03 | 5.66 |
| `voice_quality.jitter_local_percent` | 296 | -0.00 | -0.00 | 1.24 |
| `voice_quality.raw_h1_h2_db` | 296 | -0.04 | -0.03 | 2.40 |
| `voice_quality.shimmer_local_percent` | 296 | -0.00 | -0.00 | 1.61 |

## Classification flips

**Runs** — `benchmarks.baseline_delta` from `benchmarks.run` (`pvqd-pilot`), 2026-10-14 at `aafb4ef04` → 2026-10-24 at `69821b198`.

| entry_id | metric | from | to |
|---|---|---|---|
| `pvqd-la5003-enss` | `formant_dispersion` | androgynous | feminine |
| `pvqd-pt006-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-pt127-enss` | `formant_dispersion` | androgynous | feminine |
