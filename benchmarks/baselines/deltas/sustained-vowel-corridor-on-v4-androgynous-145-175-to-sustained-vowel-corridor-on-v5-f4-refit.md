# Baseline delta: `sustained-vowel-corridor-on-v4-androgynous-145-175` → `sustained-vowel-corridor-on-v5-f4-refit`

- Entries in common: 10
- Entries only in `sustained-vowel-corridor-on-v4-androgynous-145-175`: 0
- Entries only in `sustained-vowel-corridor-on-v5-f4-refit`: 0

## Four-formant F4 refit (#1351)

When the ceiling search's five-formant winner shows a broad F4 next to a narrow F5, the search fits four formants at the same ceiling and takes only F4 from that fit when the fit keeps F1–F3 within the identity limit and narrows F4. `sustained-vowel-corridor-on-v5-f4-refit` comes from a fresh `--subset all` run (corridor on) at `7ab924da` on the Linux x86_64 agent host. The refit is adopted only on `spaa-female-e`: F4 moves from 3382.3 Hz to 3947.1 Hz, dispersion from 890.6 Hz to 1060.1 Hz and VTL from 19.65 cm to 16.51 cm, and the row carries the adopted-refit versions for those three fields. Its F1–F3 are unchanged. An independent cepstral envelope places this vowel's F4 at 3,866 Hz and autocorrelation LPC at 3,912 Hz.

On the other nine entries three values move by one rounding step: `spaa-female-a` F2 1384.6 Hz to 1384.7 Hz, `spaa-female-u` dispersion 1022.1 Hz to 1022.0 Hz and `spaa-male-u` H1–A3 12.35 dB to 12.34 dB. v4 was blessed on macOS arm64, and these steps are the size of the arm64 versus x86_64 differences in [docs/validation-platform-differences.md](../../../docs/validation-platform-differences.md). Five entries also gain a PVQD voice-quality rating block. `spaa-female-e` has none because its estimated SNR of 25.7 dB is below the model's signal-quality limit, the same reason four other entries have none. The corridor-off leg does not run the ceiling search and is unchanged.

## Metric shifts

| Metric | Count | Mean Δ | Median Δ | Max \|Δ\| |
|---|---|---|---|---|
| `formants.f1_median` | 10 | +0.00 | +0.00 | 0.00 |
| `formants.f2_median` | 10 | +0.01 | +0.00 | 0.10 |
| `formants.f3_median` | 10 | +0.00 | +0.00 | 0.00 |
| `formants.f4_median` | 10 | +56.48 | +0.00 | 564.80 |
| `formants.formant_ceiling_hz` | 10 | +0.00 | +0.00 | 0.00 |
| `formants.formant_dispersion_hz` | 10 | +16.94 | +0.00 | 169.50 |
| `formants.per_vowel.aggregate.f1_median` | 10 | +0.00 | +0.00 | 0.00 |
| `formants.per_vowel.aggregate.f2_median` | 10 | +0.00 | +0.00 | 0.00 |
| `formants.per_vowel.aggregate.f3_median` | 10 | +0.00 | +0.00 | 0.00 |
| `formants.vtl_cm` | 10 | -0.31 | +0.00 | 3.14 |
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
| `voice_quality.corrected_h1_h2_db` | 10 | +0.00 | +0.00 | 0.00 |
| `voice_quality.cpps_db` | 10 | +0.00 | +0.00 | 0.00 |
| `voice_quality.h1_a3_db` | 10 | -0.00 | +0.00 | 0.01 |
| `voice_quality.hammarberg_index_db` | 10 | +0.00 | +0.00 | 0.00 |
| `voice_quality.jitter_local_percent` | 10 | +0.00 | +0.00 | 0.00 |
| `voice_quality.raw_h1_h2_db` | 10 | +0.00 | +0.00 | 0.00 |
| `voice_quality.shimmer_local_percent` | 10 | +0.00 | +0.00 | 0.00 |
| `voice_quality.spectral_slope_db_per_oct` | 10 | +0.00 | +0.00 | 0.00 |

## Classification flips

_None._
