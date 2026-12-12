# Baseline bless: `sustained-vowel-corridor-on-v1` (`sustained-vowel:corridor-on`)

This is the first baseline for the corridor-on leg of the sustained-vowel suite.
The leg runs the suite with `optimize_formant_ceiling` on, which
is the production default; the corridor-off legs keep the pinned ceiling and
remain the continuity baselines. No earlier corridor-on baseline exists, so
the generated delta at the end compares against the corridor-off baseline
`sustained-vowel-v17-voicing-boundary` and shows the effect of the ceiling
search on these ten recordings.

The leg could not be blessed before the corridor ceiling search fix (merge
`3c5b11dc`). On `main` before that change, the search picked a 6500 Hz ceiling for `spaa-male-u` at which
the tracker lost F2 and reported 2641 Hz, and the run failed the
harness invariant that male and female /e/ keep a higher F2 than /u/. The fix
added a plausibility floor and an identity-continuity cost to the search, and
stamps corridor-on formants with new method versions:
`formants.formant_dispersion_hz` and `formants.vtl_cm` `"2"`,
`formants.f1_median` to `f3_median` `"3"`. This bundle records those versions,
so `CORRIDOR=on SUITE=sustained-vowel make bench-compare` no longer reports a
method mismatch on formant rows.

## Run

- Command: `uv run python -m benchmarks.run --suite sustained-vowel --subset all --corridor on`
- Commit: `3c5b11dc` (merge of the fix), clean worktree, macOS arm64, Python 3.14.2, Parselmouth 0.4.7.
- Self-comparison against the new baseline: 10 files, 0 failures, 0 warnings.
  The `/e/` above `/u/` F2 invariant is part of that comparison and passes.

## Sustained vowels, corridor on, before and after the fix

Before: `main` at `e4256c4e`, from the corridor validation campaign. After: this
bundle. Nine of the ten entries are identical apart from timestamps.

**Runs** — `benchmarks.run` (sustained-vowel, corridor on), at `e4256c4e` (date unknown) → 2026-09-24 at `3c5b11dc`. Numbers last changed on 2026-09-24 in `e252f7a2`.

| Entry | Ceiling before | F1 / F2 / F3 before (Hz) | Ceiling after | F1 / F2 / F3 after (Hz) |
|---|---:|---|---:|---|
| `spaa-male-u` | 6500 | 484.3 / 2641.2 / 2869.2 | 5250 | 376.2 / 800.0 / 2604.1 |
| other 9 entries | | unchanged | | unchanged |

Male /e/ F2 (1756.9 Hz) is above male /u/ F2 (800.0 Hz), and female /e/ F2
(2166.9 Hz) is above female /u/ F2 (755.3 Hz). `spaa-male-u` F2 is below
1000 Hz.

## Corridor off against corridor on in this bundle

**Runs** — Baseline comparison from `benchmarks.run` (`sustained-vowel`), 2026-09-22 at `d2eaf152d` (corridor off) → 2026-09-24 at `3c5b11dcb` (corridor on).

| Entry | Corridor-off ceiling | Corridor-off F1 / F2 / F3 (Hz) | Corridor-on ceiling | Corridor-on F1 / F2 / F3 (Hz) | Dispersion off → on (Hz) |
|---|---:|---|---:|---|---|
| `spaa-female-a` | 5500 | 1049.1 / 1389.8 / 2771.6 | 6500 | 1050.1 / 1384.6 / 2788.9 | 920.1 → 1079.9 |
| `spaa-female-e` | 5500 | 647.1 / 2166.9 / 2867.6 | 5500 | 647.1 / 2166.9 / 2867.6 | 890.4 → 890.4 |
| `spaa-female-i` | 5500 | 273.0 / 2593.0 / 3556.9 | 6500 | 270.8 / 2590.8 / 3579.8 | 1183.0 → 1162.8 |
| `spaa-female-o` | 5500 | 763.5 / 1101.8 / 2763.5 | 5750 | 766.6 / 1101.9 / 2751.3 | 1099.5 → 1080.1 |
| `spaa-female-u` | 5500 | 380.6 / 693.7 / 2630.3 | 4750 | 436.7 / 755.3 / 2642.7 | 1029.9 → 1022.3 |
| `spaa-male-a` | 5000 | 679.5 / 1160.1 / 2647.6 | 5250 | 676.0 / 1159.9 / 2643.1 | 858.8 → 858.5 |
| `spaa-male-e` | 5000 | 467.1 / 1731.3 / 2522.1 | 6000 | 476.0 / 1756.9 / 2633.9 | 869.9 → 888.6 |
| `spaa-male-i` | 5000 | 328.8 / 2108.6 / 2699.1 | 5750 | 329.1 / 2128.4 / 2722.9 | 915.2 → 919.0 |
| `spaa-male-o` | 5000 | 574.2 / 1035.5 / 2605.9 | 4750 | 569.7 / 1033.0 / 2603.1 | 882.3 → 882.1 |
| `spaa-male-u` | 5000 | 377.4 / 794.3 / 2607.0 | 5250 | 376.2 / 800.0 / 2604.1 | 949.9 → 948.0 |

The largest dispersion move is `spaa-female-a` (+159.8 Hz), where the search
picks 6500 Hz and F4 moves from 3655.5 to 4181.8 Hz; F1 to F3 move by less
than 18 Hz. That entry is identical before and after the fix. The one
classification flip, `spaa-female-i` formant dispersion feminine → androgynous,
comes from a 20.2 Hz dispersion change at the category boundary.

## KlattGrid synthetic anchors, gold-standard corridor on

Command: `uv run python -m benchmarks.run --suite gold-standard --subset all --corridor on`
at `3c5b11dc`. The targets are exact at synthesis time; tolerances are the
gold-standard manifest's (F1 120 Hz or 8 %, F2 180 Hz or 8 %, F3 220 Hz or 8 %).

**Run** — `benchmarks.run` (gold-standard, corridor on) at `3c5b11dc` (run date unknown). Numbers last changed on 2026-09-24 in `e252f7a2`.

| Anchor | Ceiling | F1 / F2 / F3 measured (Hz) | Target (Hz) | Signed error F1 / F2 / F3 (Hz) | Within tolerance |
|---|---:|---|---|---|---|
| `male_like-low_f0-a` | 4750 | 799.4 / 1192.3 / 2295.9 | 800 / 1200 / 2300 | -0.6 / -7.7 / -4.1 | yes |
| `male_like-low_f0-i` | 5000 | 298.5 / 2295.9 / 3087.0 | 300 / 2300 / 3100 | -1.5 / -4.1 / -13.0 | yes |
| `male_like-mid_f0-a` | 4750 | 803.9 / 1197.3 / 2290.8 | 800 / 1200 / 2300 | +3.9 / -2.7 / -9.2 | yes |
| `male_like-mid_f0-i` | 5000 | 306.7 / 2289.8 / 3091.7 | 300 / 2300 / 3100 | +6.7 / -10.2 / -8.3 | yes |
| `male_like-high_f0-a` | 4750 | 783.3 / 1217.5 / 2308.5 | 800 / 1200 / 2300 | -16.7 / +17.5 / +8.5 | yes |
| `male_like-high_f0-i` | 5250 | 317.0 / 2307.0 / 3094.7 | 300 / 2300 / 3100 | +17.0 / +7.0 / -5.3 | yes |
| `female_like-low_f0-a` | 4500 | 807.5 / 1169.8 / 2285.2 | 800 / 1200 / 2300 | +7.5 / -30.2 / -14.8 | yes |
| `female_like-low_f0-i` | 5250 | 335.4 / 2301.8 / 3099.7 | 300 / 2300 / 3100 | +35.4 / +1.8 / -0.3 | yes |
| `female_like-mid_f0-a` | 5000 | 825.9 / 1230.0 / 2310.9 | 800 / 1200 / 2300 | +25.9 / +30.0 / +10.9 | yes |
| `female_like-mid_f0-i` | 6500 | 323.9 / 2337.5 / 3207.7 | 300 / 2300 / 3100 | +23.9 / +37.5 / +107.7 | yes |
| `female_like-high_f0-a` | 4500 | 767.0 / 1228.6 / 2278.8 | 800 / 1200 / 2300 | -33.0 / +28.6 / -21.2 | yes |
| `female_like-high_f0-i` | 5000 | 297.3 / 2290.6 / 3069.9 | 300 / 2300 / 3100 | -2.7 / -9.4 / -30.1 | yes |

Summed |F1| + |F2| + |F3| error: 594.9 Hz, the same as on `main` before the fix
and within the 595 Hz limit set by the engine-accuracy fixes (`28dd64ae9`). No anchor is outside tolerance.

## Ceiling-selection survey (66 WAVs)

`uv run python -m benchmarks.corridor_survey run` at `3c5b11dc`, compared with
`benchmarks.corridor_survey compare` against the campaign's "before" survey on
`main` at `61a2edfd` (before the fix). The survey covers the corpus `28dd64ae9` used:
gold-standard, the public-seed robustness subset and sustained-vowel.

- The chosen ceiling changed on 2 of 66 entries.
- KlattGrid synthetic anchors, summed |F1| + |F2| + |F3| error: 594.9 Hz before, 594.9 Hz after.

**Runs** — `benchmarks.corridor_survey` (gold-standard, public-seed robustness and sustained-vowel) at `61a2edfd` → `3c5b11dc` (run dates unknown). Numbers last changed on 2026-09-24 in `e252f7a2`.

| Suite | Entry | Ceiling | F1 / F2 / F3 before (Hz) | F1 / F2 / F3 after (Hz) |
|---|---|---|---|---|
| gold-standard | `gold-standard-spaa-male-u` | 6500 → 5250 | 484.3 / 2641.2 / 2869.2 | 376.2 / 800.0 / 2604.1 |
| sustained-vowel | `spaa-male-u` | 6500 → 5250 | 484.3 / 2641.2 / 2869.2 | 376.2 / 800.0 / 2604.1 |

Neither changed entry has a known formant target, so the survey reports no
signed error for them.

## Corridor-off legs

Run at `3c5b11dc` against the existing corridor-off baselines, which are not
re-blessed here:

**Runs** — `make bench-gold`, `make bench-robustness` and `make bench-compare SUITE=sustained-vowel` (corridor off) at `3c5b11dc` (run dates unknown). Numbers last changed on 2026-09-24 in `e252f7a2`.

| Command | Baseline | Failures | Warnings |
|---|---|---:|---:|
| `make bench-gold` | `gold-standard-v0.7-voicing-boundary` | 0 | 2 |
| `make bench-robustness` | `public-seed-v20-voicing-boundary` | 0 | 0 |
| `SUITE=sustained-vowel make bench-compare` | `sustained-vowel-v17-voicing-boundary` | 0 | 0 |

The two gold-standard warnings are `voice_quality.shimmer_local_percent` on
`synthetic-vq-breathy-a` and `synthetic-vq-rough-a`, which do not depend on
formants; the corridor validation campaign recorded the same two warnings.

## Generated delta against the corridor-off baseline

`uv run python -m benchmarks.baseline_delta sustained-vowel-v17-voicing-boundary sustained-vowel-corridor-on-v1`

- Entries in common: 10
- Entries only in `sustained-vowel-v17-voicing-boundary`: 0
- Entries only in `sustained-vowel-corridor-on-v1`: 0

### Metric shifts

**Runs** — `benchmarks.baseline_delta` from `benchmarks.run` (`sustained-vowel`), 2026-09-22 at `d2eaf152d` (corridor off) → 2026-09-24 at `3c5b11dcb` (corridor on).

| Metric | Count | Mean Δ | Median Δ | Max \|Δ\| |
|---|---|---|---|---|
| `formants.f1_median` | 10 | +5.80 | +0.15 | 56.10 |
| `formants.f2_median` | 10 | +10.27 | +0.05 | 61.60 |
| `formants.f3_median` | 10 | +16.58 | +6.20 | 111.80 |
| `formants.f4_median` | 10 | +48.02 | -1.45 | 526.30 |
| `formants.formant_ceiling_hz` | 10 | +350.00 | +250.00 | 1000.00 |
| `formants.formant_dispersion_hz` | 10 | +13.27 | -0.25 | 159.80 |
| `formants.per_vowel.aggregate.f1_median` | 10 | +6.83 | +0.40 | 53.50 |
| `formants.per_vowel.aggregate.f2_median` | 10 | +12.15 | +4.10 | 47.50 |
| `formants.per_vowel.aggregate.f3_median` | 7 | +6.03 | +0.00 | 23.70 |
| `formants.vtl_cm` | 10 | -0.26 | +0.01 | 2.81 |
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
| `voice_quality.corrected_h1_h2_db` | 10 | -0.07 | +0.00 | 2.06 |
| `voice_quality.cpps_db` | 10 | +0.00 | +0.00 | 0.00 |
| `voice_quality.h1_a3_db` | 10 | +0.69 | -0.05 | 9.02 |
| `voice_quality.jitter_local_percent` | 10 | +0.00 | +0.00 | 0.00 |
| `voice_quality.raw_h1_h2_db` | 10 | +0.00 | +0.00 | 0.00 |
| `voice_quality.shimmer_local_percent` | 10 | +0.00 | +0.00 | 0.00 |

### Classification flips

**Runs** — `benchmarks.baseline_delta` from `benchmarks.run` (`sustained-vowel`), 2026-09-22 at `d2eaf152d` (corridor off) → 2026-09-24 at `3c5b11dcb` (corridor on).

| entry_id | metric | from | to |
|---|---|---|---|
| `spaa-female-i` | `formant_dispersion` | feminine | androgynous |
