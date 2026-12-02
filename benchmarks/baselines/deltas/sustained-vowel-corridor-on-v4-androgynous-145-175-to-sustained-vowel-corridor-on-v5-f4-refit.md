# Baseline delta: `sustained-vowel-corridor-on-v4-androgynous-145-175` → `sustained-vowel-corridor-on-v5-f4-refit`

- Entries in common: 10
- Entries only in `sustained-vowel-corridor-on-v4-androgynous-145-175`: 0
- Entries only in `sustained-vowel-corridor-on-v5-f4-refit`: 0

## Four-formant F4 refit

When the ceiling search's five-formant winner shows a broad F4 next to a narrow F5, the search fits four formants at the same ceiling and takes only F4 from that fit when the fit keeps F1–F3 within the identity limit, puts F4 above the winner's F3 and narrows F4. `sustained-vowel-corridor-on-v5-f4-refit` comes from a fresh `--subset all` run (corridor on) at `406466671` on macOS arm64, the platform of v4. The refit is adopted only on `spaa-female-e` (`formants.f4_refit_adopted`): F4 moves from 3382.3 Hz to 3947.1 Hz, dispersion from 890.6 Hz to 1060.1 Hz and VTL from 19.65 cm to 16.51 cm. Its F1–F3 are unchanged, and no measurement moves on the other nine entries. An independent cepstral envelope places this vowel's F4 at 3,866 Hz and autocorrelation LPC at 3,912 Hz.

All ten entries carry the method versions of ADR 0013 (settings alone choose them), which differ from v4's on every formant field, corrected H1–H2, H1–A3 and coherence. The voice-quality ratings come from the PVQD model retrained on those versions.

## Metric shifts

**Runs** — `benchmarks.baseline_delta` from `benchmarks.run` (`sustained-vowel`, corridor on), 2026-11-05 at `55069f6d0` → 2026-11-23 at `b5d31cc23`.

| Metric | Count | Mean Δ | Median Δ | Max \|Δ\| |
|---|---|---|---|---|
| `formants.f1_median` | 10 | +0.00 | +0.00 | 0.00 |
| `formants.f2_median` | 10 | +0.00 | +0.00 | 0.00 |
| `formants.f3_median` | 10 | +0.00 | +0.00 | 0.00 |
| `formants.f4_median` | 10 | +56.48 | +0.00 | 564.80 |
| `formants.formant_ceiling_hz` | 10 | +0.00 | +0.00 | 0.00 |
| `formants.formant_dispersion_hz` | 10 | +16.95 | +0.00 | 169.50 |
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
| `voice_quality.h1_a3_db` | 10 | +0.00 | +0.00 | 0.00 |
| `voice_quality.hammarberg_index_db` | 10 | +0.00 | +0.00 | 0.00 |
| `voice_quality.jitter_local_percent` | 10 | +0.00 | +0.00 | 0.00 |
| `voice_quality.raw_h1_h2_db` | 10 | +0.00 | +0.00 | 0.00 |
| `voice_quality.shimmer_local_percent` | 10 | +0.00 | +0.00 | 0.00 |
| `voice_quality.spectral_slope_db_per_oct` | 10 | +0.00 | +0.00 | 0.00 |

## Classification flips

_None._
