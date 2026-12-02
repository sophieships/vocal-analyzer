# Baseline delta: `public-seed-v22-sibilant-flatness` → `public-seed-v23-16khz`

- Entries in common: 73
- Entries only in `public-seed-v22-sibilant-flatness`: 0
- Entries only in `public-seed-v23-16khz`: 0

## 16 kHz analysis rate

`public-seed-v22-sibilant-flatness` was analysed from 44.1 kHz 16-bit normalized WAVs with preprocessing off. `public-seed-v23-16khz` comes from a fresh `--subset all` run at `69821b19` on this Mac (macOS arm64) with the corpus normalized to 16 kHz 32-bit PCM by production's `preprocess_audio` and analysed with preprocessing on, as production does (decision 3 of the 2026-10-24 architecture design). No analyzer code changed; every delta below comes from the input rate and the normalization.

Entries in common: 73. Values compared per family (one value per entry and metric), the largest absolute shift, and the values outside the comparison tolerance:

**Runs** — Baseline comparison from `benchmarks.run` (`public-seed`), 2026-10-11 at `c177a912a` → 2026-10-24 at `69821b198`.

| Family | Values | Max \|Δ\| | At | Outside tolerance |
|---|---|---|---|---|
| Pitch | 584 | 23.50 | `control-high-f0-cmu-bdl-a0001-220hz` `pitch.min` | 5 |
| Formants (F1-F4, ceiling, per-vowel) | 576 | 356.40 | `control-noise-heavy-cmu-rms-a0010` `formants.per_vowel.aggregate.f2_median` | 6 |
| Dispersion | 72 | 36.90 | `control-noise-cmu-rms-a0010` `formants.formant_dispersion_hz` | 0 |
| VTL | 72 | 0.56 | `control-noise-cmu-rms-a0010` `formants.vtl_cm` | 1 |
| CPPS | 73 | 1.53 | `control-high-f0-cmu-bdl-a0001-220hz` `voice_quality.cpps_db` | 0 |
| HNR | 73 | 1.30 | `emov-bea-amused-0001` `harmonicity.mean_hnr_db` | 0 |
| Harmonic (H1-H2 raw/corrected, H1*-A3*, tilt) | 288 | 2.44 | `control-noise-medium-cmu-rms-a0010` `voice_quality.h1_a3_db` | 10 |
| Jitter, shimmer | 146 | 2.74 | `control-noise-heavy-cmu-rms-a0010` `voice_quality.shimmer_local_percent` | 1 |
| Intensity | 73 | 58.54 | `ravdess-actor02-sad` `intensity.mean_db` | 8 |
| Sibilant moments | 248 | 1005.90 | `ravdess-actor01-happy-low` `sibilants.center_of_gravity_hz` | 17 |
| Alpha ratio, Hammarberg, spectral slope (no tolerance) | 217 | 2.58 | `control-noise-heavy-cmu-rms-a0010` `voice_quality.alpha_ratio_db` | 0 |

Harmonic metrics (raw and corrected H1-H2, H1*-A3*): 204 of 216 values (94.4%) move by less than 1.0 dB. Mean shift: `raw_h1_h2_db` +0.04 dB (median -0.01), `corrected_h1_h2_db` +0.03 dB (median +0.00), `h1_a3_db` +0.07 dB (median +0.09); local jitter +0.022 points.

### Values outside tolerance

**Runs** — Baseline comparison from `benchmarks.run` (`public-seed`), 2026-10-11 at `c177a912a` → 2026-10-24 at `69821b198`.

| Entry | Metric | Before | After | Δ | Allowed | Cause |
|---|---|---|---|---|---|---|
| `control-high-f0-cmu-bdl-a0001-220hz` | `pitch.max` | 325.40 | 343.70 | +18.30 | 9.76 | 1 |
| `control-high-f0-cmu-bdl-a0001-220hz` | `pitch.min` | 140.20 | 163.70 | +23.50 | 8.00 | 1 |
| `ravdess-actor01-calm-high` | `pitch.range` | 60.80 | 47.10 | -13.70 | 8.00 | 2 |
| `ravdess-actor01-fearful` | `pitch.max` | 186.80 | 196.20 | +9.40 | 8.00 | 2 |
| `ravdess-actor01-fearful` | `pitch.range` | 79.30 | 88.60 | +9.30 | 8.00 | 2 |
| `control-high-f0-cmu-bdl-a0001-220hz` | `formants.f2_median` | 1443.80 | 1571.40 | +127.60 | 120.00 | 1 |
| `control-high-f0-cmu-bdl-a0001-220hz` | `formants.per_vowel.aggregate.f2_median` | 1702.40 | 1938.80 | +236.40 | 120.00 | 1 |
| `control-noise-heavy-cmu-rms-a0010` | `formants.f1_median` | 481.70 | 571.60 | +89.90 | 80.00 | 3 |
| `control-noise-heavy-cmu-rms-a0010` | `formants.per_vowel.aggregate.f1_median` | 492.80 | 670.10 | +177.30 | 80.00 | 3 |
| `control-noise-heavy-cmu-rms-a0010` | `formants.per_vowel.aggregate.f2_median` | 1795.60 | 1439.20 | -356.40 | 120.00 | 3 |
| `thorsten-6583be` | `formants.per_vowel.aggregate.f1_median` | 539.40 | 384.30 | -155.10 | 80.00 | 4 |
| `control-noise-cmu-rms-a0010` | `formants.vtl_cm` | 15.93 | 16.49 | +0.56 | 0.48 | 3 |
| `cmu-bdl-a0010` | `voice_quality.h1_a3_db` | 1.91 | 0.88 | -1.03 | 1.00 | 5 |
| `control-boundary-cmu-bdl-a0001-165hz` | `voice_quality.corrected_h1_h2_db` | 3.34 | 2.17 | -1.17 | 1.00 | 1 |
| `control-boundary-cmu-bdl-a0001-165hz` | `voice_quality.raw_h1_h2_db` | 0.76 | -0.39 | -1.15 | 1.00 | 1 |
| `control-noise-medium-cmu-rms-a0010` | `voice_quality.h1_a3_db` | 9.85 | 7.41 | -2.44 | 1.00 | 3 |
| `control-stereo-cmu-bdl-a0010` | `voice_quality.h1_a3_db` | 1.91 | 0.88 | -1.03 | 1.00 | 6 |
| `control-stereo-offset-cmu-bdl-a0010` | `voice_quality.h1_a3_db` | 7.03 | 8.59 | +1.56 | 1.00 | 5 |
| `ravdess-actor01-calm-high` | `voice_quality.h1_a3_db` | 11.73 | 13.34 | +1.61 | 1.17 | 5 |
| `thorsten-6583be` | `voice_quality.h1_a3_db` | 8.83 | 11.18 | +2.35 | 1.00 | 5 |
| `thorsten-ce775b` | `voice_quality.corrected_h1_h2_db` | 9.05 | 7.83 | -1.22 | 1.00 | 5 |
| `thorsten-ce775b` | `voice_quality.raw_h1_h2_db` | 4.23 | 3.03 | -1.20 | 1.00 | 5 |
| `control-noise-heavy-cmu-rms-a0010` | `voice_quality.shimmer_local_percent` | 6.25 | 8.99 | +2.74 | 1.56 | 3 |
| `ravdess-actor01-angry-high` | `intensity.mean_db` | 40.30 | 43.68 | +3.38 | 3.00 | 7 |
| `ravdess-actor01-angry-low` | `intensity.mean_db` | 13.99 | 23.09 | +9.10 | 3.00 | 7 |
| `ravdess-actor01-disgust` | `intensity.mean_db` | 15.31 | 21.42 | +6.11 | 3.00 | 7 |
| `ravdess-actor01-sad` | `intensity.mean_db` | 9.45 | 13.37 | +3.92 | 3.00 | 7 |
| `ravdess-actor02-angry-high` | `intensity.mean_db` | -10.41 | 32.57 | +42.98 | 3.00 | 7 |
| `ravdess-actor02-calm-low` | `intensity.mean_db` | 13.35 | 20.35 | +7.00 | 3.00 | 7 |
| `ravdess-actor02-neutral` | `intensity.mean_db` | -24.19 | 18.53 | +42.72 | 3.00 | 7 |
| `ravdess-actor02-sad` | `intensity.mean_db` | -41.58 | 16.96 | +58.54 | 3.00 | 7 |
| `control-boundary-cmu-bdl-a0001-165hz` | `sibilants.kurtosis` | 3.92 | 12.17 | +8.25 | 1.00 | 1 |
| `control-boundary-cmu-bdl-a0001-165hz` | `sibilants.skewness` | -1.16 | -2.04 | -0.88 | 0.50 | 1 |
| `control-boundary-cmu-slt-a0001-170hz` | `sibilants.kurtosis` | 20.43 | 21.63 | +1.20 | 1.00 | 1 |
| `control-clipped-hard-ravdess-actor01-neutral` | `sibilants.kurtosis` | 5.13 | 7.63 | +2.50 | 1.00 | 8 |
| `control-clipped-ravdess-actor01-neutral` | `sibilants.kurtosis` | 5.13 | 7.63 | +2.50 | 1.00 | 8 |
| `control-high-f0-cmu-bdl-a0001-220hz` | `sibilants.kurtosis` | 8.38 | 5.29 | -3.09 | 1.00 | 1 |
| `control-high-f0-cmu-bdl-a0001-220hz` | `sibilants.skewness` | -2.38 | -1.83 | +0.55 | 0.50 | 1 |
| `control-mp3-128k-cmu-slt-a0001` | `sibilants.kurtosis` | 20.62 | 19.26 | -1.35 | 1.00 | 9 |
| `control-mp3-32k-cmu-slt-a0001` | `sibilants.center_of_gravity_hz` | 6073.30 | 6634.70 | +561.40 | 500.00 | 9 |
| `control-mp3-32k-cmu-slt-a0001` | `sibilants.kurtosis` | 16.10 | 20.69 | +4.59 | 1.00 | 9 |
| `control-mp3-32k-cmu-slt-a0001` | `sibilants.skewness` | -2.34 | -3.60 | -1.26 | 0.50 | 9 |
| `control-mp3-cmu-slt-a0001` | `sibilants.kurtosis` | 21.25 | 18.52 | -2.73 | 1.00 | 9 |
| `ravdess-actor01-happy-low` | `sibilants.center_of_gravity_hz` | 5602.20 | 4596.30 | -1005.90 | 500.00 | 10 |
| `ravdess-actor01-happy-low` | `sibilants.skewness` | -0.64 | 0.04 | +0.68 | 0.50 | 10 |
| `ravdess-actor01-happy-low` | `sibilants.spread_hz` | 1717.60 | 1262.60 | -455.00 | 300.00 | 10 |
| `ravdess-actor01-sad` | `sibilants.kurtosis` | 12.68 | 14.96 | +2.28 | 1.00 | 10 |
| `ravdess-actor01-sad` | `sibilants.skewness` | 1.44 | 2.06 | +0.61 | 0.50 | 10 |

Measured before and missing now (sibilants): `control-noise-heavy-cmu-rms-a0010`, `ravdess-actor01-calm-high`. No candidate frame passes the sibilant gate at 16 kHz (cause 10).

Causes:

1. Pitch-shift control: the control is rebuilt from the 16 kHz base, and ffmpeg's resampler now low-passes the shifted signal at 8 kHz, so the control audio itself differs from the 44.1 kHz one.
2. Frame selection: the extreme or spread statistic comes from a few frames whose pitch-candidate path changes on the 16 kHz sample grid; the median stays within tolerance.
3. Noise control: the white noise is added to the 16 kHz base at the same per-sample level, so all of its power now falls in 0-8 kHz, 4.4 dB more per hertz (10·log10(22050/8000)) than when it was spread to 22 kHz.
4. Per-vowel aggregate on few segments: the vowel segments and their frames change with the voicing decisions on the 16 kHz grid, and the aggregate rests on a handful of them.
5. Harmonic peak choice: H1, H2 and A3 are read from the spectrum of the 16 kHz signal; H1*-A3* takes the harmonic nearest F3 and the corrections use F1-F3, so a different peak or a shifted formant moves the value by more than 1 dB on this entry.
6. Stereo control of `cmu-bdl-a0010`: moves with its base row, which shifts by the same amount.
7. Old baseline artifact: the 44.1 kHz normalized WAVs were 16-bit, which rounded RAVDESS's quiet stretches to digital silence; each all-zero frame scores -300 dB in the arithmetic dB mean. The normalized files are now 32-bit and match production's in-memory resample (`ravdess-actor02-sad` -41.58 dB before, 16.96 dB now).
8. Clipping control: the clipping is applied to the 16 kHz base; the clipped harmonics that fold into the sibilant band differ.
9. MP3 control: the encoder now receives 16 kHz input (MPEG-2 Layer III in place of MPEG-1 at 44.1 kHz), with a different low-pass and frame layout.
10. Sibilant frame selection: sibilant moments come from a few frames chosen by voicing and the 1-8 kHz flatness gate, both of which move with the input chain; the moments of the selected frames shift.

### Sample-rate controls

All three controls are built from the normalized `cmu-clb-a0010`, which is now 16 kHz.

- `control-16khz-cmu-clb-a0010` is identical to its base row on every toleranced metric.
  The base row itself now matches what the old 16 kHz control measured (F1 to F4,
  dispersion and CPPS within 0.1 of `public-seed-v22` `control-16khz-cmu-clb-a0010`).
- `control-22khz-cmu-clb-a0010` is within tolerance of its base row but not identical:
  10 toleranced metrics differ, the largest being F2 median +3.8 Hz and dispersion -0.4 Hz.
  The control upsamples the 16 kHz base to 22.05 kHz and production's preprocessing
  resamples it back to 16 kHz; that round trip does not return the original samples exactly.
- `control-low-sr-cmu-clb-a0010` stays at 8 kHz, because production never upsamples and
  `LOW_SAMPLE_RATE_SKIP_HZ` reads the input rate: formants and harmonic metrics are still
  skipped, and its pitch differs from the base row as it did in `public-seed-v22`
  (minimum 146.7 Hz against 129.3 Hz).

The controls stay in the suite: the 16 kHz one now checks that a file already at the
analysis rate passes through unchanged, and the 22.05 kHz one checks the downsampling path.

`control-noise-heavy-cmu-rms-a0010` now expects `no_sibilant_detected` in place of
`sibilant_low_coverage` and `heuristic_detector` (cause 3: every candidate frame fails the
flatness gate).

## Metric shifts

**Runs** — `benchmarks.baseline_delta` from `benchmarks.run` (`public-seed`), 2026-10-11 at `c177a912a` → 2026-10-24 at `69821b198`.

| Metric | Count | Mean Δ | Median Δ | Max \|Δ\| |
|---|---|---|---|---|
| `formants.f1_median` | 72 | +1.01 | +0.00 | 89.90 |
| `formants.f2_median` | 72 | +5.48 | +0.00 | 127.60 |
| `formants.f3_median` | 72 | +2.65 | +0.10 | 96.90 |
| `formants.f4_median` | 72 | -0.11 | +0.25 | 85.90 |
| `formants.formant_ceiling_hz` | 72 | +0.00 | +0.00 | 0.00 |
| `formants.formant_dispersion_hz` | 72 | -0.62 | +0.00 | 36.90 |
| `formants.per_vowel.aggregate.f1_median` | 72 | -1.05 | +0.00 | 177.30 |
| `formants.per_vowel.aggregate.f2_median` | 72 | -0.77 | +0.10 | 356.40 |
| `formants.per_vowel.aggregate.f3_median` | 72 | +1.91 | -0.10 | 100.50 |
| `formants.vtl_cm` | 72 | +0.01 | +0.00 | 0.56 |
| `harmonicity.mean_hnr_db` | 73 | +0.18 | +0.10 | 1.30 |
| `intensity.mean_db` | 73 | +2.10 | +0.00 | 58.54 |
| `pitch.max` | 73 | +0.19 | +0.00 | 18.30 |
| `pitch.mean` | 73 | -0.07 | +0.00 | 1.80 |
| `pitch.median` | 73 | -0.02 | +0.00 | 2.20 |
| `pitch.min` | 73 | +0.30 | +0.00 | 23.50 |
| `pitch.percentage_voiced` | 73 | +0.00 | +0.00 | 0.02 |
| `pitch.range` | 73 | -0.12 | +0.00 | 13.70 |
| `pitch.std_dev` | 73 | -0.02 | +0.00 | 2.10 |
| `pitch.std_dev_semitones` | 73 | -0.00 | +0.00 | 0.16 |
| `sibilants.center_of_gravity_hz` | 62 | -18.49 | +0.00 | 1005.90 |
| `sibilants.kurtosis` | 62 | +0.26 | +0.00 | 8.25 |
| `sibilants.skewness` | 62 | -0.01 | +0.00 | 1.26 |
| `sibilants.spread_hz` | 62 | -6.26 | +0.00 | 455.00 |
| `voice_quality.corrected_h1_h2_db` | 72 | +0.03 | +0.00 | 1.22 |
| `voice_quality.cpps_db` | 73 | -0.09 | +0.00 | 1.53 |
| `voice_quality.h1_a3_db` | 72 | +0.07 | +0.09 | 2.44 |
| `voice_quality.jitter_local_percent` | 73 | +0.02 | +0.00 | 0.64 |
| `voice_quality.raw_h1_h2_db` | 72 | +0.04 | -0.01 | 1.20 |
| `voice_quality.shimmer_local_percent` | 73 | +0.12 | +0.01 | 2.74 |

## Classification flips

_None._
