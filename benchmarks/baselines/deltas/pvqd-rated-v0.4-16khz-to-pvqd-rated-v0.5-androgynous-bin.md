# Baseline delta: `pvqd-rated-v0.4-16khz` → `pvqd-rated-v0.5-androgynous-bin`

## Androgynous pitch bin 145–175 Hz

`pvqd-rated-v0.5-androgynous-bin` comes from a fresh `--subset all` corridor-off run at
`b170731d7` on macOS arm64, clean worktree. Every measured value is identical to
`pvqd-rated-v0.4-16khz` (table below). The 36 pitch classification flips are the
androgynous reference range change merged in `69bd71e1a` (merge `090c7dd5f`,
30 Oct 2026): the bin moved from 155–165 Hz to 145–175 Hz. Each flipped entry has a pitch
median between 145.8 and 174.4 Hz and outside 155–165 Hz, and no other entry flipped.

Not blessed here: the weekly Linux run reports `pvqd-la5003-enss` `pitch.range` 223.0 Hz
against 211.8 Hz (allowed 10.59) and a `formant_dispersion` flip from feminine to androgynous,
on 25 Oct (`0329fbfcf`, run 40191007421) and 1 Nov (`f96f033d2`, run 41312713829). macOS gives
211.8 Hz and the blessed dispersion class at the bless commit and at `55069f6d0`, so it is a
macOS/Linux difference that started with the 16 kHz bundle; re-blessing on this Mac does not
change it.

Self-comparison against the new baseline: 296 files, 0 failures, 0 warnings.

- Entries in common: 296
- Entries only in `pvqd-rated-v0.4-16khz`: 0
- Entries only in `pvqd-rated-v0.5-androgynous-bin`: 0

## Metric shifts

**Runs** — `benchmarks.baseline_delta` from `benchmarks.run` (`pvqd-pilot`), 2026-10-24 at `69821b198` → 2026-11-05 at `b170731d7`.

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
| `voice_quality.cpps_db` | 296 | +0.00 | +0.00 | 0.00 |
| `voice_quality.h1_a3_db` | 296 | +0.00 | +0.00 | 0.00 |
| `voice_quality.hammarberg_index_db` | 296 | +0.00 | +0.00 | 0.00 |
| `voice_quality.jitter_local_percent` | 296 | +0.00 | +0.00 | 0.00 |
| `voice_quality.raw_h1_h2_db` | 296 | +0.00 | +0.00 | 0.00 |
| `voice_quality.shimmer_local_percent` | 296 | +0.00 | +0.00 | 0.00 |
| `voice_quality.spectral_slope_db_per_oct` | 296 | +0.00 | +0.00 | 0.00 |

## Classification flips

**Runs** — `benchmarks.baseline_delta` from `benchmarks.run` (`pvqd-pilot`), 2026-10-24 at `69821b198` → 2026-11-05 at `b170731d7`.

| entry_id | metric | from | to |
|---|---|---|---|
| `pvqd-bl01-enss` | `pitch` | feminine | androgynous |
| `pvqd-bl06-enss` | `pitch` | feminine | androgynous |
| `pvqd-bl12-enss` | `pitch` | masculine | androgynous |
| `pvqd-bl13-enss` | `pitch` | feminine | androgynous |
| `pvqd-la1009-enss` | `pitch` | masculine | androgynous |
| `pvqd-la7003-enss` | `pitch` | feminine | androgynous |
| `pvqd-la7004-enss` | `pitch` | feminine | androgynous |
| `pvqd-la7007-enss` | `pitch` | feminine | androgynous |
| `pvqd-la9004-enss` | `pitch` | feminine | androgynous |
| `pvqd-la9015-enss` | `pitch` | feminine | androgynous |
| `pvqd-nyu1003-enss` | `pitch` | masculine | androgynous |
| `pvqd-nyu1004-enss` | `pitch` | masculine | androgynous |
| `pvqd-nyu1009-enss` | `pitch` | feminine | androgynous |
| `pvqd-nyu1026-enss` | `pitch` | feminine | androgynous |
| `pvqd-pt007-enss` | `pitch` | masculine | androgynous |
| `pvqd-pt022-enss` | `pitch` | feminine | androgynous |
| `pvqd-pt028-enss` | `pitch` | masculine | androgynous |
| `pvqd-pt029-enss` | `pitch` | feminine | androgynous |
| `pvqd-pt038-enss` | `pitch` | feminine | androgynous |
| `pvqd-pt051-enss` | `pitch` | masculine | androgynous |
| `pvqd-pt070-enss` | `pitch` | masculine | androgynous |
| `pvqd-pt073-enss` | `pitch` | feminine | androgynous |
| `pvqd-pt086-enss` | `pitch` | feminine | androgynous |
| `pvqd-pt095-enss` | `pitch` | masculine | androgynous |
| `pvqd-pt100-enss` | `pitch` | masculine | androgynous |
| `pvqd-pt102-enss` | `pitch` | feminine | androgynous |
| `pvqd-pt104-enss` | `pitch` | feminine | androgynous |
| `pvqd-pt109-enss` | `pitch` | masculine | androgynous |
| `pvqd-pt110-enss` | `pitch` | feminine | androgynous |
| `pvqd-pt111-enss` | `pitch` | feminine | androgynous |
| `pvqd-pt114-enss` | `pitch` | feminine | androgynous |
| `pvqd-pt130-enss` | `pitch` | masculine | androgynous |
| `pvqd-sj30007-enss` | `pitch` | feminine | androgynous |
| `pvqd-sj5001-enss` | `pitch` | feminine | androgynous |
| `pvqd-sj5014-enss` | `pitch` | feminine | androgynous |
| `pvqd-sj5019-enss` | `pitch` | masculine | androgynous |
