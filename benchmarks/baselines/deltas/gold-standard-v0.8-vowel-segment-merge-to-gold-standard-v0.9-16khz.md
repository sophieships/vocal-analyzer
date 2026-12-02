# Baseline delta: `gold-standard-v0.8-vowel-segment-merge` → `gold-standard-v0.9-16khz`

- Entries in common: 49
- Entries only in `gold-standard-v0.8-vowel-segment-merge`: 0
- Entries only in `gold-standard-v0.9-16khz`: 0

## 16 kHz analysis rate

`gold-standard-v0.8-vowel-segment-merge` was analysed from 44.1 kHz 16-bit normalized WAVs with preprocessing off. `gold-standard-v0.9-16khz` comes from a fresh `--subset all` run at `69821b19` on this Mac (macOS arm64) with the corpus normalized to 16 kHz 32-bit PCM by production's `preprocess_audio` and analysed with preprocessing on, as production does (decision 3 of the 2026-10-24 architecture design). No analyzer code changed; every delta below comes from the input rate and the normalization.

Entries in common: 49. Values compared per family (one value per entry and metric), the largest absolute shift, and the values outside the comparison tolerance:

**Runs** — Baseline comparison from `benchmarks.run` (`gold-standard`), 2026-10-11 at `fd646d543` → 2026-10-24 at `69821b198`.

| Family | Values | Max \|Δ\| | At | Outside tolerance |
|---|---|---|---|---|
| Pitch | 392 | 10.10 | `ptdb-tug-f03-si831` `pitch.range` | 1 |
| Formants (F1-F4, ceiling, per-vowel) | 392 | 119.20 | `ptdb-tug-m03-sx93` `formants.per_vowel.aggregate.f2_median` | 0 |
| Dispersion | 49 | 10.10 | `gold-standard-spaa-female-a` `formants.formant_dispersion_hz` | 0 |
| VTL | 49 | 0.21 | `gold-standard-spaa-female-a` `formants.vtl_cm` | 0 |
| CPPS | 49 | 0.64 | `synthetic-formant-female_like-mid_f0-i` `voice_quality.cpps_db` | 0 |
| HNR | 49 | 58.40 | `synthetic-formant-male_like-low_f0-i` `harmonicity.mean_hnr_db` | 12 |
| Harmonic (H1-H2 raw/corrected, H1*-A3*, tilt) | 196 | 5.59 | `ptdb-tug-f06-sa2` `voice_quality.h1_a3_db` | 16 |
| Jitter, shimmer | 98 | 0.67 | `ptdb-tug-f02-sx48` `voice_quality.shimmer_local_percent` | 0 |
| Intensity | 49 | 0.92 | `ptdb-tug-f04-sx138` `intensity.mean_db` | 0 |
| Sibilant moments | 92 | 289.30 | `ptdb-tug-m03-sx93` `sibilants.center_of_gravity_hz` | 1 |
| Alpha ratio, Hammarberg, spectral slope (no tolerance) | 147 | 0.07 | `synthetic-formant-female_like-low_f0-a` `voice_quality.spectral_slope_db_per_oct` | 0 |

Harmonic metrics (raw and corrected H1-H2, H1*-A3*): 128 of 147 values (87.1%) move by less than 1.0 dB. Mean shift: `raw_h1_h2_db` +0.07 dB (median +0.02), `corrected_h1_h2_db` +0.07 dB (median +0.05), `h1_a3_db` -0.20 dB (median +0.07); local jitter -0.001 points.

### Values outside tolerance

**Runs** — Baseline comparison from `benchmarks.run` (`gold-standard`), 2026-10-11 at `fd646d543` → 2026-10-24 at `69821b198`.

| Entry | Metric | Before | After | Δ | Allowed | Cause |
|---|---|---|---|---|---|---|
| `ptdb-tug-f03-si831` | `pitch.range` | 154.10 | 164.20 | +10.10 | 8.00 | 1 |
| `synthetic-formant-female_like-high_f0-a` | `harmonicity.mean_hnr_db` | 65.90 | 50.90 | -15.00 | 3.30 | 2 |
| `synthetic-formant-female_like-high_f0-i` | `harmonicity.mean_hnr_db` | 68.10 | 45.10 | -23.00 | 3.40 | 2 |
| `synthetic-formant-female_like-mid_f0-a` | `harmonicity.mean_hnr_db` | 93.70 | 49.40 | -44.30 | 4.69 | 2 |
| `synthetic-formant-female_like-mid_f0-i` | `harmonicity.mean_hnr_db` | 90.80 | 42.50 | -48.30 | 4.54 | 2 |
| `synthetic-formant-male_like-high_f0-i` | `harmonicity.mean_hnr_db` | 54.50 | 47.70 | -6.80 | 2.73 | 2 |
| `synthetic-formant-male_like-low_f0-a` | `harmonicity.mean_hnr_db` | 114.00 | 60.40 | -53.60 | 5.70 | 2 |
| `synthetic-formant-male_like-low_f0-i` | `harmonicity.mean_hnr_db` | 108.70 | 50.30 | -58.40 | 5.44 | 2 |
| `synthetic-formant-male_like-mid_f0-a` | `harmonicity.mean_hnr_db` | 72.30 | 61.50 | -10.80 | 3.62 | 2 |
| `synthetic-formant-male_like-mid_f0-i` | `harmonicity.mean_hnr_db` | 61.80 | 48.30 | -13.50 | 3.09 | 2 |
| `synthetic-vq-breathy-a` | `harmonicity.mean_hnr_db` | 25.60 | 30.10 | +4.50 | 2.00 | 3 |
| `synthetic-vq-clean-a` | `harmonicity.mean_hnr_db` | 72.60 | 61.70 | -10.90 | 3.63 | 2 |
| `synthetic-vq-rough-a` | `harmonicity.mean_hnr_db` | 17.20 | 21.70 | +4.50 | 2.00 | 3 |
| `gold-standard-spaa-female-e` | `voice_quality.corrected_h1_h2_db` | 9.60 | 10.93 | +1.33 | 1.00 | 4 |
| `gold-standard-spaa-female-e` | `voice_quality.raw_h1_h2_db` | 5.28 | 6.61 | +1.33 | 1.00 | 4 |
| `ptdb-tug-f06-sa2` | `voice_quality.h1_a3_db` | 17.01 | 11.42 | -5.59 | 1.70 | 4 |
| `ptdb-tug-m03-sx93` | `voice_quality.h1_a3_db` | 3.28 | -0.30 | -3.58 | 1.00 | 4 |
| `synthetic-formant-female_like-high_f0-a` | `voice_quality.h1_a3_db` | -3.42 | -5.54 | -2.12 | 1.00 | 4 |
| `synthetic-formant-female_like-high_f0-i` | `voice_quality.h1_a3_db` | 4.17 | 2.46 | -1.71 | 1.00 | 4 |
| `synthetic-formant-female_like-low_f0-a` | `voice_quality.corrected_h1_h2_db` | 3.04 | 1.93 | -1.11 | 1.00 | 4 |
| `synthetic-formant-female_like-low_f0-a` | `voice_quality.raw_h1_h2_db` | 1.42 | 0.30 | -1.12 | 1.00 | 4 |
| `synthetic-formant-female_like-low_f0-i` | `voice_quality.h1_a3_db` | 6.38 | 7.69 | +1.31 | 1.00 | 4 |
| `synthetic-formant-female_like-low_f0-i` | `voice_quality.raw_h1_h2_db` | -3.82 | -4.88 | -1.06 | 1.00 | 4 |
| `synthetic-formant-male_like-low_f0-a` | `voice_quality.corrected_h1_h2_db` | 4.01 | 2.34 | -1.67 | 1.00 | 4 |
| `synthetic-formant-male_like-low_f0-a` | `voice_quality.h1_a3_db` | 3.35 | 2.23 | -1.12 | 1.00 | 4 |
| `synthetic-formant-male_like-low_f0-a` | `voice_quality.raw_h1_h2_db` | 3.54 | 1.87 | -1.67 | 1.00 | 4 |
| `synthetic-formant-male_like-low_f0-i` | `voice_quality.corrected_h1_h2_db` | 4.06 | 2.36 | -1.70 | 1.00 | 4 |
| `synthetic-formant-male_like-low_f0-i` | `voice_quality.h1_a3_db` | 9.89 | 8.52 | -1.37 | 1.00 | 4 |
| `synthetic-formant-male_like-low_f0-i` | `voice_quality.raw_h1_h2_db` | 1.23 | -0.48 | -1.71 | 1.00 | 4 |
| `ptdb-tug-f03-si831` | `sibilants.kurtosis` | 22.26 | 15.44 | -6.82 | 1.00 | 5 |

Causes:

1. Frame selection: the extreme or spread statistic comes from a few frames whose pitch-candidate path changes on the 16 kHz sample grid; the median stays within tolerance.
2. Noiseless synthetic vowel: the KlattGrid source (44.1 kHz) has no aperiodic component, so HNR measures how exactly consecutive sampled periods repeat. At 44.1 kHz some of these F0s span a whole number of samples (90 Hz is 490 samples: 108.7-114.0 dB); at 16 kHz none does (90 Hz is 177.8 samples) and the resampling residue sets HNR at 42-62 dB, still 20 dB or more above any natural voice in the suites.
3. Synthetic breathy/rough vowel: its seeded noise is white to 22.05 kHz in the 44.1 kHz source; downsampling to 16 kHz removes the 8-22.05 kHz part, 64% of the noise power, which raises HNR by 4.4 dB (10·log10(22050/8000)); measured +4.5 dB on both.
4. Harmonic peak choice: H1, H2 and A3 are read from the spectrum of the 16 kHz signal; H1*-A3* takes the harmonic nearest F3 and the corrections use F1-F3, so a different peak or a shifted formant moves the value by more than 1 dB on this entry.
5. Sibilant frame selection: sibilant moments come from a few frames chosen by voicing and the 1-8 kHz flatness gate, both of which move with the input chain; the moments of the selected frames shift.

## Metric shifts

**Runs** — `benchmarks.baseline_delta` from `benchmarks.run` (`gold-standard`), 2026-10-11 at `fd646d543` → 2026-10-24 at `69821b198`.

| Metric | Count | Mean Δ | Median Δ | Max \|Δ\| |
|---|---|---|---|---|
| `formants.f1_median` | 49 | +0.62 | +0.00 | 20.10 |
| `formants.f2_median` | 49 | +0.19 | +0.00 | 19.40 |
| `formants.f3_median` | 49 | +1.60 | +0.00 | 18.00 |
| `formants.f4_median` | 49 | -0.70 | +0.00 | 34.10 |
| `formants.formant_ceiling_hz` | 49 | +0.00 | +0.00 | 0.00 |
| `formants.formant_dispersion_hz` | 49 | -0.25 | +0.00 | 10.10 |
| `formants.per_vowel.aggregate.f1_median` | 49 | +1.88 | +0.00 | 29.80 |
| `formants.per_vowel.aggregate.f2_median` | 49 | -2.41 | +0.00 | 119.20 |
| `formants.per_vowel.aggregate.f3_median` | 49 | -0.30 | +0.00 | 72.20 |
| `formants.vtl_cm` | 49 | +0.01 | +0.00 | 0.21 |
| `harmonicity.mean_hnr_db` | 49 | -5.41 | +0.20 | 58.40 |
| `intensity.mean_db` | 49 | -0.26 | -0.10 | 0.92 |
| `pitch.max` | 49 | +0.04 | +0.00 | 5.00 |
| `pitch.mean` | 49 | +0.02 | +0.00 | 0.60 |
| `pitch.median` | 49 | +0.06 | +0.00 | 2.30 |
| `pitch.min` | 49 | -0.14 | +0.00 | 6.90 |
| `pitch.percentage_voiced` | 49 | +0.00 | +0.00 | 0.01 |
| `pitch.range` | 49 | +0.18 | +0.00 | 10.10 |
| `pitch.std_dev` | 49 | +0.03 | +0.00 | 1.50 |
| `pitch.std_dev_semitones` | 49 | +0.00 | +0.00 | 0.09 |
| `sibilants.center_of_gravity_hz` | 23 | +14.16 | +0.00 | 289.30 |
| `sibilants.kurtosis` | 23 | -0.25 | +0.00 | 6.82 |
| `sibilants.skewness` | 23 | -0.00 | +0.00 | 0.19 |
| `sibilants.spread_hz` | 23 | -9.09 | +0.00 | 235.30 |
| `voice_quality.corrected_h1_h2_db` | 49 | +0.07 | +0.05 | 1.70 |
| `voice_quality.cpps_db` | 49 | -0.02 | +0.00 | 0.64 |
| `voice_quality.h1_a3_db` | 49 | -0.20 | +0.07 | 5.59 |
| `voice_quality.jitter_local_percent` | 49 | -0.00 | -0.00 | 0.29 |
| `voice_quality.raw_h1_h2_db` | 49 | +0.07 | +0.02 | 1.71 |
| `voice_quality.shimmer_local_percent` | 49 | +0.02 | +0.00 | 0.67 |

## Classification flips

_None._
