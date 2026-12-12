# Baseline delta: `pvqd-rated-v0.2-vowel-segment-merge` → `pvqd-rated-v0.3-sibilant-flatness`

- Entries in common: 296
- Entries only in `pvqd-rated-v0.2-vowel-segment-merge`: 0
- Entries only in `pvqd-rated-v0.3-sibilant-flatness`: 0

## Attribution

`pvqd-rated-v0.2-vowel-segment-merge` was blessed at `3724b9a5` (2026-10-11). This bundle
comes from a fresh 296-file run at `aafb4ef0` (main, 2026-10-14), macOS 27.0.1 arm64,
Python 3.11.14, numpy 2.4.4, parselmouth 0.4.7, corridor off.

The only engine change that moves this suite is `dc076f196`: sibilant candidate frames
must now have a 1-8 kHz spectral flatness of at most 0.45, and the sibilant moments
(`center_of_gravity_hz`, `spread_hz`, `skewness`, `kurtosis`) moved from method version 3
to 4. Against the old bundle the run fails 9 checks, all on those moments, and 283
entries carry the method-version warning.

- Sibilant moments change on 68 of the 283 measured entries. No entry gains or loses a
  measurement; the 13 entries without a sibilant result are the same in both bundles.
- `sibilants.segment_count` changes on 26 entries: 23 lose segments and 3 gain them
  (`pvqd-pt012-enss` 9 to 15, `pvqd-pt047-enss` 17 to 18, `pvqd-pt085-enss` 3 to 8, where
  the gate splits segments); 1503 segments become 1491. `total_duration_s` changes on 67.
- Apart from `recording_date`, every other stored field is identical on all 296 entries: pitch, whole-recording and
  per-vowel formants, HNR, intensity, CPPS, jitter, shimmer, H1-H2 and H1*-A3*. No
  classification flips. `aafb4ef04` (formant ceiling ranking), merged between the two blesses,
  moves nothing in this suite.
- The nine failing values are the same on macOS and on the Linux fleet runner
  (run 38545577115), for example `pvqd-la1001-enss` kurtosis 9.858 on both.
- `pvqd_perception_artifacts` records the current runtime artifact hash
  (`9d6b3440...`). The hash in the previous bundle (`3abc9ed1...`) predates 7521fcb8,
  which added the declared method versions to the artifact; the model version is
  still `pvqd-perception-v1`.

## Metric shifts

**Runs** — `benchmarks.baseline_delta` from `benchmarks.run` (`pvqd-pilot`), 2026-10-11 at `3724b9a5d` → 2026-10-14 at `aafb4ef04`.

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
| `sibilants.center_of_gravity_hz` | 283 | +7.12 | +0.00 | 416.50 |
| `sibilants.kurtosis` | 283 | +0.06 | +0.00 | 2.41 |
| `sibilants.skewness` | 283 | -0.01 | +0.00 | 0.57 |
| `sibilants.spread_hz` | 283 | -7.60 | +0.00 | 371.80 |
| `voice_quality.corrected_h1_h2_db` | 296 | +0.00 | +0.00 | 0.00 |
| `voice_quality.cpps_db` | 296 | +0.00 | +0.00 | 0.00 |
| `voice_quality.h1_a3_db` | 296 | +0.00 | +0.00 | 0.00 |
| `voice_quality.jitter_local_percent` | 296 | +0.00 | +0.00 | 0.00 |
| `voice_quality.raw_h1_h2_db` | 296 | +0.00 | +0.00 | 0.00 |
| `voice_quality.shimmer_local_percent` | 296 | +0.00 | +0.00 | 0.00 |

## Classification flips

_None._
