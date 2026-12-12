# Baseline bless: `pvqd-rated-corridor-on-v1-perception-v3` (`pvqd-pilot:corridor-on`)

This is the first baseline for the corridor-on leg of the PVQD suite. The leg runs
the suite with `optimize_formant_ceiling` on, as production analyses do. Only those analyses
get a PVQD perception rating, so this bundle is the one that carries the
`pvqd-perception-v3` predictions; the corridor-off leg stays the continuity baseline.

## Run

- Command: `uv run python -m benchmarks.run --suite pvqd-pilot --subset all --corridor on`
- Commit: `b170731d7`, clean worktree, macOS arm64, one run (862 s wall clock, load average
  4.0 at the start and 4.6 at the end).
- Self-comparison against the new baseline: 296 files, 0 failures, 0 warnings, with the
  four CAPE-V ratings compared at 5 points each.
- 275 files get a rating (271 externally validated, 4 experimental through the reduced-order
  retry) and 21 get none. Under `pvqd-perception-v2` the same audio gives the same counts and
  the same 21 unrated files.
- Every acoustic value is identical to the corridor-on run at `55069f6d0` that trained the
  model; only the predictions differ.

## Predictions, `pvqd-perception-v2` → `pvqd-perception-v3`

Same 275 rated files, v2 predictions from the corridor-on run at `55069f6d0`. Δ is v3 − v2.
The model is fitted on these files, so these are in-sample differences, not agreement.

**Runs** — `benchmarks.run` (PVQD, corridor on), at `55069f6d0` (earlier run date unknown) → 2026-11-05 at `b170731d7`. Numbers last changed on 2026-11-05 in `ba913a3d`.

| Rating | Count | Mean Δ | Median Δ | Max \|Δ\| | \|Δ\| > 5 | v2 at 100 | v3 at 100 |
|---|---|---|---|---|---|---|---|
| `severity` | 275 | +0.17 | +0.32 | 15.54 | 72 | 1 | 1 |
| `roughness` | 275 | -0.04 | +0.07 | 16.74 | 19 | 0 | 0 |
| `breathiness` | 275 | +0.32 | +0.41 | 9.75 | 14 | 0 | 0 |
| `strain` | 275 | +0.09 | +0.18 | 9.42 | 21 | 0 | 0 |

Comparing the `55069f6d0` run with v2 predictions against this bundle fails on 126 rating
values, so the comparison catches a model change.

## Corridor on against corridor off

No earlier corridor-on PVQD baseline exists, so the generated delta below compares against the
corridor-off baseline `pvqd-rated-v0.5-androgynous-bin` and shows the effect of the ceiling
search on these recordings.

## Metric shifts

**Runs** — `benchmarks.baseline_delta` from `benchmarks.run` (`pvqd-pilot`), corridor off → on, both on 2026-11-05 at `b170731d7`.

| Metric | Count | Mean Δ | Median Δ | Max \|Δ\| |
|---|---|---|---|---|
| `formants.f1_median` | 296 | +10.17 | +3.30 | 490.50 |
| `formants.f2_median` | 296 | -13.70 | -9.10 | 609.60 |
| `formants.f3_median` | 296 | -35.19 | -28.15 | 890.40 |
| `formants.f4_median` | 296 | -76.14 | -49.65 | 1204.30 |
| `formants.formant_ceiling_hz` | 296 | -243.24 | -250.00 | 1000.00 |
| `formants.formant_dispersion_hz` | 296 | -28.04 | -18.85 | 375.30 |
| `formants.per_vowel.aggregate.f1_median` | 296 | +25.00 | +7.20 | 596.80 |
| `formants.per_vowel.aggregate.f2_median` | 296 | -40.78 | -7.15 | 971.80 |
| `formants.per_vowel.aggregate.f3_median` | 296 | -40.16 | -19.85 | 716.30 |
| `formants.vtl_cm` | 296 | +0.41 | +0.26 | 4.99 |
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
| `voice_quality.corrected_h1_h2_db` | 296 | +0.19 | +0.00 | 8.87 |
| `voice_quality.cpps_db` | 296 | +0.00 | +0.00 | 0.00 |
| `voice_quality.h1_a3_db` | 296 | +1.35 | +0.60 | 18.25 |
| `voice_quality.hammarberg_index_db` | 296 | +0.00 | +0.00 | 0.00 |
| `voice_quality.jitter_local_percent` | 296 | +0.00 | +0.00 | 0.00 |
| `voice_quality.raw_h1_h2_db` | 296 | +0.00 | +0.00 | 0.00 |
| `voice_quality.shimmer_local_percent` | 296 | +0.00 | +0.00 | 0.00 |
| `voice_quality.spectral_slope_db_per_oct` | 296 | +0.00 | +0.00 | 0.00 |

## Classification flips

**Runs** — `benchmarks.baseline_delta` from `benchmarks.run` (`pvqd-pilot`), corridor off → on, both on 2026-11-05 at `b170731d7`.

| entry_id | metric | from | to |
|---|---|---|---|
| `pvqd-bl01-enss` | `formant_dispersion` | androgynous | masculine |
| `pvqd-bl02-enss` | `formant_dispersion` | masculine | androgynous |
| `pvqd-bl06-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-bl12-enss` | `formant_dispersion` | androgynous | masculine |
| `pvqd-bl18-enss` | `formant_dispersion` | feminine | masculine |
| `pvqd-bl19-enss` | `formant_dispersion` | feminine | masculine |
| `pvqd-bl21-enss` | `formant_dispersion` | androgynous | masculine |
| `pvqd-la1003-enss` | `formant_dispersion` | androgynous | masculine |
| `pvqd-la2004-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-la7007-enss` | `formant_dispersion` | feminine | masculine |
| `pvqd-la7009-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-la8001-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-la90026-enss` | `formant_dispersion` | androgynous | masculine |
| `pvqd-la9008-enss` | `formant_dispersion` | feminine | masculine |
| `pvqd-la9020-enss` | `formant_dispersion` | androgynous | feminine |
| `pvqd-la9024-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-la9025-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-nyu1002-enss` | `formant_dispersion` | feminine | masculine |
| `pvqd-nyu1010-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-nyu1011-enss` | `formant_dispersion` | androgynous | masculine |
| `pvqd-nyu1017-enss` | `formant_dispersion` | androgynous | masculine |
| `pvqd-nyu1018-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-nyu1025-enss` | `formant_dispersion` | masculine | feminine |
| `pvqd-pt016-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-pt018-enss` | `formant_dispersion` | androgynous | masculine |
| `pvqd-pt019-enss` | `formant_dispersion` | androgynous | masculine |
| `pvqd-pt024-enss` | `formant_dispersion` | androgynous | masculine |
| `pvqd-pt028-enss` | `formant_dispersion` | feminine | masculine |
| `pvqd-pt029-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-pt046-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-pt052-enss` | `formant_dispersion` | androgynous | feminine |
| `pvqd-pt060-enss` | `formant_dispersion` | masculine | feminine |
| `pvqd-pt066-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-pt069-enss` | `formant_dispersion` | androgynous | masculine |
| `pvqd-pt071-enss` | `formant_dispersion` | masculine | androgynous |
| `pvqd-pt079-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-pt082-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-pt090-enss` | `formant_dispersion` | androgynous | masculine |
| `pvqd-pt097-enss` | `formant_dispersion` | androgynous | masculine |
| `pvqd-pt103-enss` | `formant_dispersion` | androgynous | masculine |
| `pvqd-pt107-enss` | `formant_dispersion` | androgynous | masculine |
| `pvqd-pt111-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-pt112-enss` | `formant_dispersion` | androgynous | masculine |
| `pvqd-pt117-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-pt121-enss` | `formant_dispersion` | feminine | masculine |
| `pvqd-pt123-enss` | `formant_dispersion` | androgynous | masculine |
| `pvqd-pt124-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-pt125-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-pt126-enss` | `formant_dispersion` | androgynous | masculine |
| `pvqd-pt127-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-pt130-enss` | `formant_dispersion` | androgynous | feminine |
| `pvqd-pt133-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-pt135-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-sj2013-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-sj2014-enss` | `formant_dispersion` | androgynous | feminine |
| `pvqd-sj30005-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-sj5002-enss` | `formant_dispersion` | feminine | androgynous |
| `pvqd-sj5018-enss` | `formant_dispersion` | androgynous | masculine |
| `pvqd-sj6005-enss` | `formant_dispersion` | androgynous | masculine |
