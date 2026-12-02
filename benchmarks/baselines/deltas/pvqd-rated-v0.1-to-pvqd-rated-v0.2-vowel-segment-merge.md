# Baseline delta: `pvqd-rated-v0.1` → `pvqd-rated-v0.2-vowel-segment-merge`

- Entries in common: 296
- Entries only in `pvqd-rated-v0.1`: 0
- Entries only in `pvqd-rated-v0.2-vowel-segment-merge`: 0

## Attribution

`pvqd-rated-v0.1` was blessed on 2026-06-02 at `283c04f` on macOS 26.3.1. This bundle
comes from `3724b9a5` (main, 2026-10-11) on macOS 27.0.1 arm64 with the same corpus
manifest, Python 3.14.2, parselmouth 0.4.7 and numpy 2.4.4. A second run at `e251efd2`
gave identical results; the one engine change between the two commits (`594f34163`, clipping
on both rails) moves nothing in this suite.

Pitch, HNR, intensity, CPPS, jitter, shimmer, raw H1-H2 and whole-recording F1-F4 are
unchanged on all 296 entries, and no classification flips.

### Method-version changes

Every comparison failure against `pvqd-rated-v0.1` (1759) is on a field whose analysis
method version changed since that bless, and the old baseline carries method version 1
for all of them. Merge `a001041f2` brought in the architecture-review fixes whose baselines
were blessed for the other suites in `855d77114`; the change that altered each method is
named in brackets.

**Runs** — Baseline comparison from `benchmarks.run` (`pvqd-pilot`), 2026-06-02 at `283c04f4f` → 2026-10-11 at `3724b9a5d`.

| Field | Version | Changed by | Entries moved |
|---|---|---|---|
| `formants.per_vowel.aggregate.f1_median`–`f3_median` | 1 → 4 | `a001041f2` (resonance estimators, v2), `4ce434b78` (voicing boundary, v3), `fa32c7703` (vowel-segment merge, v4) | F1 291, F2 294, F3 293 of 296 |
| `formants.per_vowel.evidence.*` | 1 → 3 | `a001041f2`, `4ce434b78` | not stored in bundles |
| `sibilants.center_of_gravity_hz`, `spread_hz`, `skewness`, `kurtosis` | 1 → 3 | `a001041f2` (sibilant moments, v2), `4ce434b78` (voicing boundary, v3) | 248 changed, 35 newly measured, 1 (`pvqd-pt104-enss`) no longer measured |
| `voice_quality.h1_a3_db`, `corrected_h1_h2_db` | 1 → 2 | `a001041f2` (Iseli correction) | 296 |
| `voice_quality.residual_h1_db` | 1 → 2 | `a001041f2` (residual refit retired) | removed on all 296; `preferred_metric` moves from `residual_h1` to `h1_a3` |

- Per-vowel aggregate: 15 entries in `pvqd-rated-v0.1` had a physically impossible
  aggregate (negative, or F1 > 1500, F2 > 4000, F3 > 5500 Hz), for example
  `pvqd-pt065-enss` F2 -37462.3 Hz and `pvqd-sj30001-enss` F3 9880.1 Hz. These are the
  negative-weight extrapolations of merging a nested vowel segment, on the Linux run too.
  None remain in this bundle; those entries account for the kilohertz-scale maxima in
  the table below. Across the other 281 entries the median absolute change is 11.6 Hz
  (F1), 38.6 Hz (F2) and 11.1 Hz (F3), with maxima of 627.9, 1833.9 and 551.7 Hz. 29
  entries change F3 between null and a value. This run does not separate the `a001041f2`,
  `4ce434b78` and `fa32c7703` shares of each change; the version stamps record that all three
  changed the method.
- Sibilants: `segment_count` and `total_duration_s` are not versioned but come from the
  same detector, and move with it. `insight_count` changes on exactly the 36 entries
  whose sibilant result appeared or disappeared (±4, the sibilant insight rows).

### Numeric changes without a method-version change

- `formants.formant_dispersion_hz`: 36 entries change by exactly 0.1 Hz, and
  `formants.vtl_cm` by 0.01 cm on 5 of them. The whole-recording F1-F4 medians these are
  computed from are identical. Each of the 36 is an entry whose exact least-squares
  slope over the 0.1 Hz-rounded medians ends in 5 at the second decimal, so
  `round(slope, 1)` sits on a tie and the last bit of `np.polyfit` decides the
  direction (39 entries have such a tie; 36 flipped). The dispersion code is unchanged
  since the bless; numpy uses the system Accelerate LAPACK, which changed with the
  macOS 26 → 27 upgrade. The public-seed bless on macOS 27 (`public-seed-v18` → `v19`)
  shows the same pattern: all 9 dispersion changes there are tie entries. The change is
  far inside the 40 Hz / 3 % dispersion tolerance.

### Text and stored-field changes

These fields are not compared by `compare against-baseline`.

- `measurement_warnings`: 116 rewordings from dec902d4, for example "High F0 can
  reduce Burg formant accuracy" becomes "High pitch makes formant tracking less
  accurate", and "SNR ≈" becomes "signal-to-noise ratio about".
- `summary`: changes on all 296 entries, from the voice-quality description following
  the H1*-A3* metric, wording in 7c0876d9 and dec902d4, and the
  per-vowel segment counts and sibilant sentences that follow the measurements above.
- `analysis_method_version` is now a per-field map; `formants.per_vowel.formant_ceiling_hz`
  is a new stored field (7bb37ca0).
- `audio_info.recording_date` is the local normalized file's date.

## Metric shifts

**Runs** — `benchmarks.baseline_delta` from `benchmarks.run` (`pvqd-pilot`), 2026-06-02 at `283c04f4f` → 2026-10-11 at `3724b9a5d`.

| Metric | Count | Mean Δ | Median Δ | Max \|Δ\| |
|---|---|---|---|---|
| `formants.f1_median` | 296 | +0.00 | +0.00 | 0.00 |
| `formants.f2_median` | 296 | +0.00 | +0.00 | 0.00 |
| `formants.f3_median` | 296 | +0.00 | +0.00 | 0.00 |
| `formants.f4_median` | 296 | +0.00 | +0.00 | 0.00 |
| `formants.formant_ceiling_hz` | 296 | +0.00 | +0.00 | 0.00 |
| `formants.formant_dispersion_hz` | 296 | +0.01 | +0.00 | 0.10 |
| `formants.per_vowel.aggregate.f1_median` | 296 | -0.17 | +0.20 | 10674.90 |
| `formants.per_vowel.aggregate.f2_median` | 296 | +60.52 | -0.70 | 39247.80 |
| `formants.per_vowel.aggregate.f3_median` | 267 | -6.44 | -0.10 | 6898.60 |
| `formants.vtl_cm` | 296 | -0.00 | +0.00 | 0.01 |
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
| `sibilants.center_of_gravity_hz` | 248 | -437.80 | -516.55 | 1778.50 |
| `sibilants.kurtosis` | 248 | +1.83 | +1.42 | 10.73 |
| `sibilants.skewness` | 248 | -1.36 | -1.36 | 3.96 |
| `sibilants.spread_hz` | 248 | -478.90 | -478.85 | 1013.80 |
| `voice_quality.corrected_h1_h2_db` | 296 | +3.29 | +3.64 | 19.92 |
| `voice_quality.cpps_db` | 296 | +0.00 | +0.00 | 0.00 |
| `voice_quality.h1_a3_db` | 296 | -21.71 | -21.68 | 40.66 |
| `voice_quality.jitter_local_percent` | 296 | +0.00 | +0.00 | 0.00 |
| `voice_quality.raw_h1_h2_db` | 296 | +0.00 | +0.00 | 0.00 |
| `voice_quality.shimmer_local_percent` | 296 | +0.00 | +0.00 | 0.00 |

## Classification flips

_None._
