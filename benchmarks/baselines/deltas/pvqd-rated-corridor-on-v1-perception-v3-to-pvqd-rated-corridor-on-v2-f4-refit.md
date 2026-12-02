# Baseline delta: `pvqd-rated-corridor-on-v1-perception-v3` → `pvqd-rated-corridor-on-v2-f4-refit`

- Entries in common: 296
- Entries only in `pvqd-rated-corridor-on-v1-perception-v3`: 0
- Entries only in `pvqd-rated-corridor-on-v2-f4-refit`: 0

## Method versions, diagnostics and ratings

`pvqd-rated-corridor-on-v2-f4-refit` comes from one `--subset all` run (corridor on) at `406466671`, clean worktree, macOS arm64 (854 s wall clock). Every entry carries the method versions of ADR 0013, which the analysis settings alone choose and which include the four-formant F4 refit, and the three search diagnostics. The refit is adopted on none of the 296 recordings (`formants.f4_refit_adopted`), and the surplus-pole retry ran on 5 (`formants.reduced_order_search_ran`), the same 5 as before.

The ratings come from the PVQD model retrained on those versions. The same 275 files are rated (271 externally validated, 4 experimental through the retry) and the same 21 are not. Δ is v2 − v1:

**Runs** — Baseline comparison from `benchmarks.run` (`pvqd-pilot`, corridor on), 2026-11-05 at `b170731d7` → 2026-11-23 at `b5d31cc23`.

| Rating | Count | Mean Δ | Median Δ | Max \|Δ\| | \|Δ\| > 5 |
|---|---|---|---|---|---|
| `severity` | 275 | +0.00 | +0.00 | 0.04 | 0 |
| `roughness` | 275 | +0.00 | +0.00 | 0.03 | 0 |
| `breathiness` | 275 | +0.00 | +0.00 | 0.04 | 0 |
| `strain` | 275 | +0.00 | +0.00 | 0.02 | 0 |

## Metric shifts

**Runs** — `benchmarks.baseline_delta` from `benchmarks.run` (`pvqd-pilot`, corridor on), 2026-11-05 at `b170731d7` → 2026-11-23 at `b5d31cc23`.

| Metric | Count | Mean Δ | Median Δ | Max \|Δ\| |
|---|---|---|---|---|
| `formants.f1_median` | 296 | +0.00 | +0.00 | 0.00 |
| `formants.f2_median` | 296 | +0.00 | +0.00 | 0.00 |
| `formants.f3_median` | 296 | +0.00 | +0.00 | 0.00 |
| `formants.f4_median` | 296 | +0.00 | +0.00 | 0.00 |
| `formants.formant_ceiling_hz` | 296 | +0.00 | +0.00 | 0.00 |
| `formants.formant_dispersion_hz` | 296 | +0.00 | +0.00 | 0.00 |
| `formants.per_vowel.aggregate.f1_median` | 296 | +0.00 | +0.00 | 0.00 |
| `formants.per_vowel.aggregate.f2_median` | 296 | +0.00 | +0.00 | 0.00 |
| `formants.per_vowel.aggregate.f3_median` | 296 | +0.00 | +0.00 | 0.00 |
| `formants.vtl_cm` | 296 | +0.00 | +0.00 | 0.00 |
| `harmonicity.mean_hnr_db` | 296 | +0.00 | +0.00 | 0.00 |
| `intensity.mean_db` | 296 | +0.00 | +0.00 | 0.00 |
| `pitch.max` | 296 | +0.00 | +0.00 | 0.00 |
| `pitch.mean` | 296 | +0.00 | +0.00 | 0.00 |
| `pitch.median` | 296 | +0.00 | +0.00 | 0.00 |
| `pitch.min` | 296 | +0.00 | +0.00 | 0.00 |
| `pitch.percentage_voiced` | 296 | +0.00 | +0.00 | 0.00 |
| `pitch.range` | 296 | +0.00 | +0.00 | 0.00 |
| `pitch.std_dev` | 296 | +0.00 | +0.00 | 0.00 |
| `pitch.std_dev_semitones` | 296 | +0.00 | +0.00 | 0.00 |
| `sibilants.center_of_gravity_hz` | 283 | +0.00 | +0.00 | 0.00 |
| `sibilants.kurtosis` | 283 | +0.00 | +0.00 | 0.00 |
| `sibilants.skewness` | 283 | +0.00 | +0.00 | 0.00 |
| `sibilants.spread_hz` | 283 | +0.00 | +0.00 | 0.00 |
| `voice_quality.alpha_ratio_db` | 296 | +0.00 | +0.00 | 0.00 |
| `voice_quality.corrected_h1_h2_db` | 296 | +0.00 | +0.00 | 0.00 |
| `voice_quality.cpps_db` | 296 | -0.00 | +0.00 | 0.01 |
| `voice_quality.h1_a3_db` | 296 | +0.00 | +0.00 | 0.00 |
| `voice_quality.hammarberg_index_db` | 296 | +0.00 | +0.00 | 0.00 |
| `voice_quality.jitter_local_percent` | 296 | +0.00 | +0.00 | 0.00 |
| `voice_quality.raw_h1_h2_db` | 296 | +0.00 | +0.00 | 0.00 |
| `voice_quality.shimmer_local_percent` | 296 | +0.00 | +0.00 | 0.00 |
| `voice_quality.spectral_slope_db_per_oct` | 296 | +0.00 | +0.00 | 0.00 |

## Classification flips

_None._
