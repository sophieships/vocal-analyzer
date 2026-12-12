# Baseline delta: `gold-standard-v0.9-16khz` → `gold-standard-v0.10-arctic-egg`

- Entries in common: 49
- Entries only in `gold-standard-v0.9-16khz`: 0
- Entries only in `gold-standard-v0.10-arctic-egg`: 30

## Metric shifts

**Runs** — `benchmarks.baseline_delta` from `benchmarks.run` (`gold-standard`), 2026-10-24 at `69821b198` → 2026-11-08 at `ed77a4bb3`.

| Metric | Count | Mean Δ | Median Δ | Max \|Δ\| |
|---|---|---|---|---|
| `formants.f1_median` | 49 | +0.00 | +0.00 | 0.00 |
| `formants.f2_median` | 49 | +0.00 | +0.00 | 0.00 |
| `formants.f3_median` | 49 | +0.00 | +0.00 | 0.00 |
| `formants.f4_median` | 49 | +0.00 | +0.00 | 0.00 |
| `formants.formant_ceiling_hz` | 49 | +0.00 | +0.00 | 0.00 |
| `formants.formant_dispersion_hz` | 49 | +0.00 | +0.00 | 0.00 |
| `formants.per_vowel.aggregate.f1_median` | 49 | +0.00 | +0.00 | 0.00 |
| `formants.per_vowel.aggregate.f2_median` | 49 | +0.00 | +0.00 | 0.00 |
| `formants.per_vowel.aggregate.f3_median` | 49 | +0.00 | +0.00 | 0.00 |
| `formants.vtl_cm` | 49 | +0.00 | +0.00 | 0.00 |
| `harmonicity.mean_hnr_db` | 49 | +0.00 | +0.00 | 0.00 |
| `intensity.mean_db` | 49 | +0.00 | +0.00 | 0.00 |
| `pitch.max` | 49 | +0.00 | +0.00 | 0.00 |
| `pitch.mean` | 49 | +0.00 | +0.00 | 0.00 |
| `pitch.median` | 49 | +0.00 | +0.00 | 0.00 |
| `pitch.min` | 49 | +0.00 | +0.00 | 0.00 |
| `pitch.percentage_voiced` | 49 | +0.00 | +0.00 | 0.00 |
| `pitch.range` | 49 | +0.00 | +0.00 | 0.00 |
| `pitch.std_dev` | 49 | +0.00 | +0.00 | 0.00 |
| `pitch.std_dev_semitones` | 49 | +0.00 | +0.00 | 0.00 |
| `sibilants.center_of_gravity_hz` | 23 | +0.00 | +0.00 | 0.00 |
| `sibilants.kurtosis` | 23 | +0.00 | +0.00 | 0.00 |
| `sibilants.skewness` | 23 | +0.00 | +0.00 | 0.00 |
| `sibilants.spread_hz` | 23 | +0.00 | +0.00 | 0.00 |
| `voice_quality.alpha_ratio_db` | 49 | +0.00 | +0.00 | 0.00 |
| `voice_quality.corrected_h1_h2_db` | 49 | +0.00 | +0.00 | 0.00 |
| `voice_quality.cpps_db` | 49 | +0.00 | +0.00 | 0.00 |
| `voice_quality.h1_a3_db` | 49 | +0.00 | +0.00 | 0.00 |
| `voice_quality.hammarberg_index_db` | 49 | +0.00 | +0.00 | 0.00 |
| `voice_quality.jitter_local_percent` | 49 | +0.00 | +0.00 | 0.00 |
| `voice_quality.raw_h1_h2_db` | 49 | +0.00 | +0.00 | 0.00 |
| `voice_quality.shimmer_local_percent` | 49 | +0.00 | +0.00 | 0.00 |
| `voice_quality.spectral_slope_db_per_oct` | 49 | +0.00 | +0.00 | 0.00 |

## Classification flips

**Runs** — `benchmarks.baseline_delta` from `benchmarks.run` (`gold-standard`), 2026-10-24 at `69821b198` → 2026-11-08 at `ed77a4bb3`.

| entry_id | metric | from | to |
|---|---|---|---|
| `gold-standard-spaa-male-e` | `pitch` | masculine | androgynous |
| `gold-standard-spaa-male-i` | `pitch` | masculine | androgynous |
| `gold-standard-spaa-male-o` | `pitch` | masculine | androgynous |
| `gold-standard-spaa-male-u` | `pitch` | masculine | androgynous |
| `synthetic-formant-female_like-low_f0-a` | `pitch` | feminine | androgynous |
| `synthetic-formant-female_like-low_f0-i` | `pitch` | feminine | androgynous |

## Entry changes

Added in `gold-standard-v0.10-arctic-egg`:
- `arctic-egg-bdl-a0001`
- `arctic-egg-bdl-a0010`
- `arctic-egg-bdl-a0030`
- `arctic-egg-bdl-a0050`
- `arctic-egg-bdl-a0100`
- `arctic-egg-bdl-a0200`
- `arctic-egg-bdl-a0300`
- `arctic-egg-bdl-a0400`
- `arctic-egg-bdl-b0100`
- `arctic-egg-bdl-b0200`
- `arctic-egg-jmk-a0001`
- `arctic-egg-jmk-a0010`
- `arctic-egg-jmk-a0030`
- `arctic-egg-jmk-a0050`
- `arctic-egg-jmk-a0100`
- `arctic-egg-jmk-a0200`
- `arctic-egg-jmk-a0300`
- `arctic-egg-jmk-a0400`
- `arctic-egg-jmk-b0100`
- `arctic-egg-jmk-b0200`
- `arctic-egg-slt-a0001`
- `arctic-egg-slt-a0010`
- `arctic-egg-slt-a0030`
- `arctic-egg-slt-a0050`
- `arctic-egg-slt-a0100`
- `arctic-egg-slt-a0200`
- `arctic-egg-slt-a0300`
- `arctic-egg-slt-a0400`
- `arctic-egg-slt-b0100`
- `arctic-egg-slt-b0200`
