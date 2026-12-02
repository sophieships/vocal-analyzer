# Baseline delta: `sustained-vowel-corridor-on-v3-16khz` → `sustained-vowel-corridor-on-v4-androgynous-145-175`

- Entries in common: 10
- Entries only in `sustained-vowel-corridor-on-v3-16khz`: 0
- Entries only in `sustained-vowel-corridor-on-v4-androgynous-145-175`: 0

## Androgynous pitch bin 145–175 Hz

The change merged in `090c7dd5f` widened the androgynous classification bin from 155–165 Hz to 145–175 Hz (`MetricRanges.classify` in `src/vocal_analyzer/models/ranges.py`). `sustained-vowel-corridor-on-v4-androgynous-145-175` comes from a fresh `--subset all` run (corridor on) at `55069f6d0` on this Mac (macOS arm64). Every metric value equals `sustained-vowel-corridor-on-v3-16khz`'s. The four flips below are the vowels whose mean pitch sits between 145 and 155 Hz (145.4–146.1 Hz). `spaa-male-a`, at 144.5 Hz, stays masculine.

## Metric shifts

**Runs** — `benchmarks.baseline_delta` from `benchmarks.run` (`sustained-vowel`, corridor on), 2026-10-24 at `69821b198` → 2026-11-05 at `55069f6d0`.

| Metric | Count | Mean Δ | Median Δ | Max \|Δ\| |
|---|---|---|---|---|
| `formants.f1_median` | 10 | +0.00 | +0.00 | 0.00 |
| `formants.f2_median` | 10 | +0.00 | +0.00 | 0.00 |
| `formants.f3_median` | 10 | +0.00 | +0.00 | 0.00 |
| `formants.f4_median` | 10 | +0.00 | +0.00 | 0.00 |
| `formants.formant_ceiling_hz` | 10 | +0.00 | +0.00 | 0.00 |
| `formants.formant_dispersion_hz` | 10 | +0.00 | +0.00 | 0.00 |
| `formants.per_vowel.aggregate.f1_median` | 10 | +0.00 | +0.00 | 0.00 |
| `formants.per_vowel.aggregate.f2_median` | 10 | +0.00 | +0.00 | 0.00 |
| `formants.per_vowel.aggregate.f3_median` | 10 | +0.00 | +0.00 | 0.00 |
| `formants.vtl_cm` | 10 | +0.00 | +0.00 | 0.00 |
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

**Runs** — `benchmarks.baseline_delta` from `benchmarks.run` (`sustained-vowel`, corridor on), 2026-10-24 at `69821b198` → 2026-11-05 at `55069f6d0`.

| entry_id | metric | from | to |
|---|---|---|---|
| `spaa-male-e` | `pitch` | masculine | androgynous |
| `spaa-male-i` | `pitch` | masculine | androgynous |
| `spaa-male-o` | `pitch` | masculine | androgynous |
| `spaa-male-u` | `pitch` | masculine | androgynous |
