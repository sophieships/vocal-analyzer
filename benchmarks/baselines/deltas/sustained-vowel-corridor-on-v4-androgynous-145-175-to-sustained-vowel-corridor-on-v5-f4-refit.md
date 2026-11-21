# Baseline delta: `sustained-vowel-corridor-on-v4-androgynous-145-175` → `sustained-vowel-corridor-on-v5-f4-refit`

- Entries in common: 10
- Entries only in `sustained-vowel-corridor-on-v4-androgynous-145-175`: 0
- Entries only in `sustained-vowel-corridor-on-v5-f4-refit`: 0

## Four-formant F4 refit (#1351)

The ceiling search now refits a five-formant winner with a broad F4 and a narrow F5 using four formants at the same ceiling, and adopts the refit when it keeps F1–F3, narrows F4, keeps F4 support and does not raise the ranking cost by more than 12. `sustained-vowel-corridor-on-v5-f4-refit` comes from a fresh `--subset all` run (corridor on) at `fa1a74a6` on the Linux x86_64 agent host. The refit is adopted only on `spaa-female-e`. On the other nine entries three values move by one rounding step: `spaa-female-a` F2 1384.6 Hz to 1384.7 Hz, `spaa-female-u` dispersion 1022.1 Hz to 1022.0 Hz and `spaa-male-u` H1–A3 12.35 dB to 12.34 dB. v4 was blessed on macOS arm64, and these steps are the size of the arm64 versus x86_64 differences in [docs/validation-platform-differences.md](../../../docs/validation-platform-differences.md). Five entries also gain a PVQD voice-quality rating block.

On `spaa-female-e`, F4 moves from 3382.3 Hz to 3947.1 Hz. An independent cepstral envelope places F4 at 3,866 Hz and autocorrelation LPC at 3,912 Hz; the earlier value sat between F3 and F4. F3 moves from 2867.6 Hz to 2934.8 Hz, dispersion from 890.6 Hz to 1057.1 Hz and VTL from 19.65 cm to 16.55 cm. The row also carries the adopted-refit method versions. The corridor-off leg does not run the ceiling search and is unchanged.

## Metric shifts

| Metric | Count | Mean Δ | Median Δ | Max \|Δ\| |
|---|---|---|---|---|
| `formants.f1_median` | 10 | +1.70 | +0.00 | 17.00 |
| `formants.f2_median` | 10 | +4.57 | +0.00 | 45.60 |
| `formants.f3_median` | 10 | +6.72 | +0.00 | 67.20 |
| `formants.f4_median` | 10 | +56.48 | +0.00 | 564.80 |
| `formants.formant_ceiling_hz` | 10 | +0.00 | +0.00 | 0.00 |
| `formants.formant_dispersion_hz` | 10 | +16.64 | +0.00 | 166.50 |
| `formants.per_vowel.aggregate.f1_median` | 10 | +1.60 | +0.00 | 16.00 |
| `formants.per_vowel.aggregate.f2_median` | 10 | +4.51 | +0.00 | 45.10 |
| `formants.per_vowel.aggregate.f3_median` | 10 | +6.65 | +0.00 | 66.50 |
| `formants.vtl_cm` | 10 | -0.31 | +0.00 | 3.10 |
| `harmonicity.mean_hnr_db` | 10 | +0.00 | +0.00 | 0.00 |
| `intensity.mean_db` | 10 | +0.00 | +0.00 | 0.00 |
| `pitch.max` | 10 | +0.00 | +0.00 | 0.00 |
| `pitch.mean` | 10 | +0.00 | +0.00 | 0.00 |
| `pitch.median` | 10 | +0.00 | +0.00 | 0.00 |
| `pitch.min` | 10 | +0.00 | +0.00 | 0.00 |
| `pitch.percentage_voiced` | 10 | +0.00 | +0.00 | 0.00 |
| `pitch.range` | 10 | +0.00 | +0.00 | 0.00 |
| `pitch.std_dev` | 10 | +0.00 | +0.00 | 0.00 |
| `pitch.std_dev_semitones` | 10 | +0.00 | +0.00 | 0.00 |
| `voice_quality.alpha_ratio_db` | 10 | +0.00 | +0.00 | 0.00 |
| `voice_quality.corrected_h1_h2_db` | 10 | -0.06 | +0.00 | 0.61 |
| `voice_quality.cpps_db` | 10 | +0.00 | +0.00 | 0.00 |
| `voice_quality.h1_a3_db` | 10 | -0.02 | +0.00 | 0.17 |
| `voice_quality.hammarberg_index_db` | 10 | +0.00 | +0.00 | 0.00 |
| `voice_quality.jitter_local_percent` | 10 | +0.00 | +0.00 | 0.00 |
| `voice_quality.raw_h1_h2_db` | 10 | +0.00 | +0.00 | 0.00 |
| `voice_quality.shimmer_local_percent` | 10 | +0.00 | +0.00 | 0.00 |
| `voice_quality.spectral_slope_db_per_oct` | 10 | +0.00 | +0.00 | 0.00 |

## Classification flips

_None._
