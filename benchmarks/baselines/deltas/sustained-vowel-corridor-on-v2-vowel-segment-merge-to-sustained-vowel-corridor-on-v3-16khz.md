# Baseline delta: `sustained-vowel-corridor-on-v2-vowel-segment-merge` → `sustained-vowel-corridor-on-v3-16khz`

- Entries in common: 10
- Entries only in `sustained-vowel-corridor-on-v2-vowel-segment-merge`: 0
- Entries only in `sustained-vowel-corridor-on-v3-16khz`: 0

## 16 kHz analysis rate

`sustained-vowel-corridor-on-v2-vowel-segment-merge` was analysed from 44.1 kHz 16-bit normalized WAVs with preprocessing off. `sustained-vowel-corridor-on-v3-16khz` comes from a fresh `--subset all` run at `69821b19` on this Mac (macOS arm64) with the corpus normalized to 16 kHz 32-bit PCM by production's `preprocess_audio` and analysed with preprocessing on, as production does (decision 3 of the 2026-10-24 architecture design). No analyzer code changed; every delta below comes from the input rate and the normalization.

Entries in common: 10. Values compared per family (one value per entry and metric), the largest absolute shift, and the values outside the comparison tolerance:

**Runs** — Baseline comparison from `benchmarks.run` (`sustained-vowel`, corridor on), 2026-10-11 at `fd646d543` → 2026-10-24 at `69821b198`.

| Family | Values | Max \|Δ\| | At | Outside tolerance |
|---|---|---|---|---|
| Pitch | 80 | 0.30 | `spaa-male-i` `pitch.max` | 0 |
| Formants (F1-F4, ceiling, per-vowel) | 80 | 250.00 | `spaa-male-a` `formants.formant_ceiling_hz` | 1 |
| Dispersion | 10 | 0.60 | `spaa-female-i` `formants.formant_dispersion_hz` | 0 |
| VTL | 10 | 0.01 | `spaa-female-o` `formants.vtl_cm` | 0 |
| CPPS | 10 | 0.02 | `spaa-female-u` `voice_quality.cpps_db` | 0 |
| HNR | 10 | 0.40 | `spaa-female-e` `harmonicity.mean_hnr_db` | 0 |
| Harmonic (H1-H2 raw/corrected, H1*-A3*, tilt) | 40 | 1.33 | `spaa-female-e` `spectral_tilt` | 2 |
| Jitter, shimmer | 20 | 0.11 | `spaa-female-o` `voice_quality.shimmer_local_percent` | 0 |
| Intensity | 10 | 0.02 | `spaa-female-o` `intensity.mean_db` | 0 |
| Alpha ratio, Hammarberg, spectral slope (no tolerance) | 30 | 0.01 | `spaa-male-a` `voice_quality.hammarberg_index_db` | 0 |

Harmonic metrics (raw and corrected H1-H2, H1*-A3*): 26 of 30 values (86.7%) move by less than 1.0 dB. Mean shift: `raw_h1_h2_db` +0.49 dB (median +0.64), `corrected_h1_h2_db` +0.49 dB (median +0.63), `h1_a3_db` +0.44 dB (median +0.57); local jitter -0.003 points.

### Values outside tolerance

**Runs** — Baseline comparison from `benchmarks.run` (`sustained-vowel`, corridor on), 2026-10-11 at `fd646d543` → 2026-10-24 at `69821b198`.

| Entry | Metric | Before | After | Δ | Allowed | Cause |
|---|---|---|---|---|---|---|
| `spaa-male-a` | `formants.formant_ceiling_hz` | 5250.00 | 5000.00 | -250.00 | 50.00 | 1 |
| `spaa-female-e` | `voice_quality.corrected_h1_h2_db` | 9.60 | 10.93 | +1.33 | 1.00 | 2 |
| `spaa-female-e` | `voice_quality.raw_h1_h2_db` | 5.28 | 6.61 | +1.33 | 1.00 | 2 |

Causes:

1. Corridor ceiling choice: the ceiling search ranks candidates by track roughness on the 16 kHz signal and picks the neighbouring step; the formants it reports stay within tolerance.
2. Harmonic peak choice: H1, H2 and A3 are read from the spectrum of the 16 kHz signal; H1*-A3* takes the harmonic nearest F3 and the corrections use F1-F3, so a different peak or a shifted formant moves the value by more than 1 dB on this entry.

## Metric shifts

**Runs** — `benchmarks.baseline_delta` from `benchmarks.run` (`sustained-vowel`, corridor on), 2026-10-11 at `fd646d543` → 2026-10-24 at `69821b198`.

| Metric | Count | Mean Δ | Median Δ | Max \|Δ\| |
|---|---|---|---|---|
| `formants.f1_median` | 10 | +0.35 | +0.00 | 3.10 |
| `formants.f2_median` | 10 | +0.02 | +0.00 | 0.60 |
| `formants.f3_median` | 10 | +0.46 | +0.00 | 4.60 |
| `formants.f4_median` | 10 | +0.03 | +0.05 | 3.20 |
| `formants.formant_ceiling_hz` | 10 | -25.00 | +0.00 | 250.00 |
| `formants.formant_dispersion_hz` | 10 | -0.04 | +0.00 | 0.60 |
| `formants.per_vowel.aggregate.f1_median` | 10 | -0.06 | +0.00 | 0.30 |
| `formants.per_vowel.aggregate.f2_median` | 10 | +0.01 | +0.00 | 0.50 |
| `formants.per_vowel.aggregate.f3_median` | 10 | +0.32 | +0.00 | 3.00 |
| `formants.vtl_cm` | 10 | +0.00 | +0.00 | 0.01 |
| `harmonicity.mean_hnr_db` | 10 | +0.17 | +0.10 | 0.40 |
| `intensity.mean_db` | 10 | -0.01 | -0.01 | 0.02 |
| `pitch.max` | 10 | -0.02 | +0.00 | 0.30 |
| `pitch.mean` | 10 | +0.00 | +0.00 | 0.00 |
| `pitch.median` | 10 | +0.00 | +0.00 | 0.00 |
| `pitch.min` | 10 | -0.01 | +0.00 | 0.10 |
| `pitch.percentage_voiced` | 10 | -0.00 | +0.00 | 0.00 |
| `pitch.range` | 10 | -0.01 | +0.00 | 0.30 |
| `pitch.std_dev` | 10 | +0.01 | +0.00 | 0.10 |
| `pitch.std_dev_semitones` | 10 | +0.00 | +0.00 | 0.00 |
| `voice_quality.corrected_h1_h2_db` | 10 | +0.49 | +0.63 | 1.33 |
| `voice_quality.cpps_db` | 10 | -0.00 | +0.00 | 0.02 |
| `voice_quality.h1_a3_db` | 10 | +0.44 | +0.57 | 1.28 |
| `voice_quality.jitter_local_percent` | 10 | -0.00 | -0.00 | 0.01 |
| `voice_quality.raw_h1_h2_db` | 10 | +0.49 | +0.64 | 1.33 |
| `voice_quality.shimmer_local_percent` | 10 | +0.01 | -0.00 | 0.11 |

## Classification flips

_None._
