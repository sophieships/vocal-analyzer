# No-change repeatability

`make bench-no-change` measures how far the metrics listed in `METRICS` in
`benchmarks/no_change.py` move between recordings of a voice that did not change. Each estimator change can report the minimal detectable change
(MDC95) it leaves beside its accuracy. The [decision replay](#pitch-and-dispersion-decisions) checks how
often a same-session threshold would label a voice as changed. The matched-sentence
pilot below estimates variation across days.

- **Strata** (`benchmarks/no_change_strata.py`). A stratum is a list of groups; a group is one
  speaker's recordings that should measure the same.
  - `same_text_same_session`: RAVDESS speech (Zenodo 1188976, CC-BY-NC-SA-4.0), 24 actors at
    48 kHz, neutral and calm only. A group is (actor, emotion, intensity, statement) and its two
    members are repetitions 1 and 2, so the signed difference is take 2 minus take 1. Neutral has
    normal intensity only; strong calm is its own group. 288 files, 144 groups.
  - `different_text_same_session`: one speaker's different sentences. PTDB-TUG (the 400 rows of
    the expansion study, 20 per speaker, 10 women and 10 men, 48 kHz, ODbL-1.0 for the database and
    DbCL-1.0 for its contents) and CMU ARCTIC `arctic_a0001`–`a0032` for bdl, clb, jmk, rms and slt
    (16 kHz).
  - `duration_k1`, `duration_k2`, `duration_k4`, `duration_k8`: each speaker's stratum-2
    sentences shuffled with a seeded draw and cut into disjoint runs of k, each run of two or more
    written end to end as one WAV (k = 1 uses the original recording). No sentence repeats inside a run or across runs of one k; leftovers are unused.
    The tables give the mean recording and voiced duration per k.
  - More strata (recording months, devices, someone's own takes) come in through
    `--groups-json`: `{"strata": [{"name", "ordered", "groups": [{"group_id", "speaker_id",
    "members": [paths relative to the file]}]}]}`.
- **Analysis**: each file goes through `analyze_file` with the app's default `AnalysisConfig`,
  the raw file as uploaded, without benchmark normalization. Fields are read with
  `metric_lookup.flatten_numeric_metrics`; formants come from `formants.whole_recording`. The
  metric list with field paths is `METRICS` in `benchmarks/no_change.py`; F0 is also reported in
  semitones (`f0_st`, 12 · log2 Hz). Speaker similarity is left out because it needs an enrolled
  reference.
- **Cache**: `benchmarks/.cache/no_change/analysis/<audio sha256>-<method key>.json` holds each
  file's numeric fields; the method key hashes the default `AnalysisConfig`, the method
  versions the analysis can stamp, and the contents of the packaged model artifacts. A rerun or a run resumed after a crash analyzes only new
  files. An engine change that leaves the configuration, method versions, and packaged artifacts
  alone needs the cache removed.
  Concatenations live in `benchmarks/.cache/no_change/concat/`.
- **Statistics** (`benchmarks/no_change_stats.py`, per metric and stratum): groups, speakers and
  recordings used, and values dropped as missing; a group left with one value contributes
  nothing. SEM is the square root of the one-way ANOVA mean square within groups; MDC95 is
  1.96 · √2 · SEM. Also the median and 95th percentile of the absolute within-group pair
  differences, the mean signed difference for ordered strata, the SD of speaker means and its
  ratio to the SEM, and 95 % percentile intervals for SEM and MDC95 from 2,000 speaker
  resamples (seed 1376).
- **Output**: `benchmarks/.artifacts/no-change.json` (git and environment metadata, corpus
  provenance, per-stratum statistics, analysis failures) and `no-change.md` beside it.
  `--corpus`, `--speaker`, `--duration-k`, `--workers` and `--seed` narrow or change a run.
- **Downloads**: RAVDESS about 208.5 MB (the audio-only speech ZIP), CMU ARCTIC about 92 to
  130 MB per speaker archive, PTDB-TUG about 1.4 MB per row (the expansion study measured 553 MB
  for 400 rows), under `benchmarks/.cache/`.

## Interpreting MDC95

The standard error of measurement (SEM) estimates the pooled within-group standard
deviation. Under independent normal errors, subtracting two recordings multiplies that
standard deviation by √2. A difference larger than 1.96 × √2 × SEM in either direction
occurs about 5% of the time when the voice is unchanged. A true change equal to MDC95
crosses the threshold about half the time. For 80% detection, the true change must be
about 1.43 × MDC95. These estimates assume the same error distribution as the
benchmark. Different devices and recording conditions can introduce systematic shifts.

## First result

One run at a157e5400 (macOS arm64, parselmouth 0.4.7, 848 source recordings, none failed).
Each cell is SEM / MDC95 in the metric's unit. The 48 s column is `duration_k8`: eight sentences
end to end, 14 s voiced on average, 60 recordings from 25 speakers.

**Run** — `make bench-no-change` (RAVDESS, PTDB-TUG and CMU ARCTIC) at `a157e5400` (run date unknown). Numbers last changed on 2026-11-15 in `48eb1cf3`.

| Metric | Same text, 3.7 s (RAVDESS) | Different text, 6.2 s | Different text, 48 s |
|---|---|---|---|
| Median F0 (Hz) | 9.58 / 26.6 | 9.27 / 25.7 | 2.73 / 7.56 |
| Median F0 (semitones) | 1.10 / 3.04 | 1.11 / 3.06 | 0.32 / 0.88 |
| Formant dispersion (Hz) | 56.7 / 157 | 66.1 / 183 | 33.9 / 94 |
| Apparent tract length (cm) | 0.85 / 2.35 | 1.12 / 3.12 | 0.65 / 1.80 |
| HNR (dB) | 1.05 / 2.91 | 1.63 / 4.51 | 0.57 / 1.57 |
| CPPS (dB) | 0.28 / 0.77 | 0.56 / 1.54 | 0.21 / 0.57 |
| H1*-A3* (dB) | 3.84 / 10.6 | 4.46 / 12.3 | 1.79 / 4.97 |
| Corrected H1*-H2* (dB) | 3.10 / 8.58 | 2.67 / 7.40 | 1.21 / 3.35 |
| Sibilant center of gravity (Hz) | 392 / 1,088 | 418 / 1,158 | 211 / 584 |
| Voice-quality perception (VAS) | 5.95 / 16.5 | 7.48 / 20.7 | 3.44 / 9.54 |

- Between two single-sentence recordings, a difference under about 26 Hz in median F0 or
  157–183 Hz in formant dispersion is within measurement variation.
- Longer recordings narrow every metric. From 6 s to 48 s the F0 SEM falls from 9.3 to 2.7 Hz
  and the dispersion SEM from 66 to 34 Hz. The 48 s dispersion interval is wide (MDC95 34 to
  157 Hz from the speaker bootstrap) because few recordings per speaker remain at k = 8: two for
  each PTDB-TUG speaker and four for each CMU ARCTIC speaker.
- Formant dispersion separates speakers weakly at sentence length: the SD of speaker means is
  1.2 to 1.5 times the SEM, against 4.9 to 5.1 for median F0. At 48 s the ratios are 2.8 and 17.

## Pitch and dispersion decisions

**Run** — `5ed8f6806`, December 14, 2026, default analysis key `7e8fad3d6f8688d9`.
In a clean checkout, run `make bench-cache-link` and then
`make bench-no-change NO_CHANGE_ARGS="--workers 2 --cache-dir $(mktemp -d)"`.
Use the default groups above and seed 1376. All 848 source recordings and 480
concatenations produced both measurements. Count each single sentence once,
excluding the duplicate `duration_k1` row.

To verify the input version, take each corpus's selected source files from
`corpus_strata`. Sort their lowercase SHA-256 hex digests, concatenate without
separators, then hash the ASCII result with SHA-256.

| Source | Files | Digest |
|---|---:|---|
| CMU ARCTIC 0.95 | 160 | `00c33d527915e13ab4f5a9def98cb31ccfb66b918f230cb138efe16ffc3bff00` |
| PTDB-TUG expansion selection | 400 | `8e83f7cf0937c214689b35852045163d2a45966a92daa40b536475b3a02f52f6` |
| RAVDESS 1188976 | 288 | `c210ed98bd6945521866d28b986e6ae727774db3601e3ed55ade49fea6a0fa50` |

### Repeat differences

Each cell gives the median and 95th percentile of absolute differences, then the
estimated MDC95, all in Hz. Pair the two same-text repetitions in order. For
the other rows, take every unordered pair within each speaker's group in
member order. Reuse of speakers and sentences across rows makes the rows
dependent. These data measure same-session variation, including text effects.

| Material | Mean seconds | Speakers | Pairs | Median pitch | Whole-recording dispersion |
|---|---:|---:|---:|---|---|
| Same sentence | 3.70 | 24 | 144 | 5.95 / 29.9 / 26.4 | 46.1 / 247.7 / 203.5 |
| Different sentences | 6.17 | 25 | 6,280 | 5.70 / 23.0 / 22.4 | 49.4 / 239.4 / 211.8 |
| Two sentences | 12.34 | 25 | 1,500 | 3.80 / 15.3 / 15.2 | 33.2 / 212.2 / 185.5 |
| Four sentences | 24.67 | 25 | 340 | 3.30 / 10.0 / 10.0 | 21.5 / 167.0 / 152.4 |
| Eight sentences | 47.93 | 25 | 50 | 1.95 / 7.73 / 7.59 | 12.6 / 89.6 / 100.7 |

### Replay the former rule

Use the cached values for `audio_info.duration_seconds`, `pitch.median` and
`formants.whole_recording.formant_dispersion_hz`. At the revision above, pass
each pair through Compare's `channelRead` and `deltaWords` with identical
methods, high pitch confidence and matching synthetic 16 kHz capture summaries.
This isolates the decision rule. The source files do not identify microphones.

Use the shorter actual duration, clamped to 3.7–48 seconds. Interpolate
linearly in log time and log Hz between 26.6 and 7.56 Hz for pitch and 157 and
94 Hz for dispersion. Below the limit the rule returned “steady”. At or above
it, count higher or lower in Tracking only, or moved inside, toward or away
with bands of 165–255 and 1175–1300 Hz. Equal band distances and differences
in distance that round to zero can still produce “steady”.

Each cell reports false directions as a percentage of all pairs, with a 95%
speaker bootstrap interval. For each row and metric, sample as many speakers
as observed with replacement 2,000 times, retaining each speaker's complete
pair counts. Take the 2.5th and 97.5th percentiles of the pooled rates.
Use one NumPy `default_rng(1376)` in the order different sentences, same
sentence, two, four and eight, with one draw matrix per row shared across
both metrics and display modes. Keep speakers in first occurrence order.
Dispersion gave the same counts in both modes.

| Material | Pitch, Tracking only | Pitch, band | Dispersion, both modes |
|---|---|---|---|
| Same sentence | 11 / 144 = 7.6% [2.8, 13.9] | 5 / 144 = 3.5% [0.7, 6.9] | 16 / 144 = 11.1% [5.6, 18.8] |
| Different sentences | 423 / 6,280 = 6.7% [3.8, 10.9] | 150 / 6,280 = 2.4% [0.9, 4.6] | 851 / 6,280 = 13.6% [8.6, 19.8] |
| Two sentences | 92 / 1,500 = 6.1% [3.0, 10.4] | 44 / 1,500 = 2.9% [0.8, 6.2] | 178 / 1,500 = 11.9% [6.7, 18.8] |
| Four sentences | 17 / 340 = 5.0% [2.2, 9.2] | 7 / 340 = 2.1% [0.3, 4.7] | 43 / 340 = 12.6% [6.3, 20.7] |
| Eight sentences | 3 / 50 = 6.0% [0, 16.0] | 0 / 50 = 0% [0, 0] | 3 / 50 = 6.0% [0, 15.6] |

With matching setups every remaining pair was called steady. The zero-event
interval is degenerate because resampling cannot create an unobserved event.
Changing one microphone identifier or omitting it withheld all 8,314 decisions
per metric and mode. Low pitch confidence alone withheld all pitch decisions
and left dispersion unchanged. Progress still showed a numerical variation
note on every pair except low-confidence pitch, even across setup gaps.

For controls, replace the second value with the first plus or minus 40 Hz
for pitch or 250 Hz for dispersion. Keep both durations. No control was
nonpositive. Tracking only named the correct sign on all 16,628 controls per
metric with matching setups. In band mode, compare the distance to the band
before and after, counting entry separately. The displayed category agreed
with the unrounded category on 16,598 pitch and 16,627 dispersion controls.
Changing or omitting the microphone identifier withheld every control.
These are changes to measured inputs and test only the display logic.

### Decision

The criterion required correct Tracking only directions on the controls and
a 95% upper limit on the false-direction rate of at most 5% in every row. Neither metric met
it. Compare now shows both values without calling the pair steady or assigning
a direction. Progress keeps the points and omits the interpolated Hz estimate.
Withholding all judgments provides no detection capability. A replacement
needs separate validation on independent speakers. The [resonance scale](RESONANCE_SCALE.md)
uses different measurements and a separate voiced-duration study.

## Matched sentence on different days

The [Saarbrücken Voice Database](https://doi.org/10.5281/zenodo.16874898)
(Pützer and Barry, Saarland University, CC BY 4.0) provides a small repeated-session
sample. In `healthy.zip`, group `overview.csv` by `SprecherID` and require distinct
`AufnahmeDatum` values. Of 13 speakers with multiple days, three have the same sentence
available on at least two days. Their first and last sessions span 75, 545 and 776 days.

To reproduce the pilot, decode each `<id>/sentences/<id>-phrase.nsp` with
`benchmarks.validation.csl.read_csl` and save the original PCM and rate as WAV.
Use `make bench-no-change NO_CHANGE_ARGS="--groups-json groups.json"` with one
unordered stratum and three groups of session IDs (22, 1359), (46, 1579, 1605) and
(1529, 1612). Each group has a distinct speaker. All seven recordings analyzed at
`aa4a77334`, averaging 1.93 s total and 1.39 s voiced.

| Metric | SEM | MDC95 | Speaker bootstrap 95% interval for MDC95 |
|---|---:|---:|---:|
| Median F0 (Hz) | 14.7 | 40.9 | 21.9–64.1 |
| Median F0 (semitones) | 1.16 | 3.21 | 1.97–4.33 |
| Formant dispersion (Hz) | 39.3 | 109 | 22.0–142 |
| Apparent tract length (cm) | 0.44 | 1.22 | 0.29–1.58 |

All seven fell short of the voiced time needed for resonance scale. The pilot mixes
session effects with possible voice and setup changes. The small sample and shorter
sentences preclude a direct estimate of the additional effect of elapsed days.

## Device replay and direction

Compare suppresses change text when known setup fingerprints differ, sample rates
straddle 16 kHz or differ by a factor of at least two, one effective bandwidth is
at most 4 kHz and the other exceeds it, or noise floors or estimated signal-to-noise
ratios differ by at least 15 dB. If the checks find no difference but either
recording lacks a setup fingerprint, Compare shows “Recording setup unknown”
and withholds change text. Level stability is descriptive. Progress breaks the
recordings line at these same boundaries.

The replay check uses [Device Recorded VCTK (Small subset version)](https://doi.org/10.7488/ds/2316)
(Sarfjoo and Yamagishi, CC BY 4.0). In the test split, take the first eight filenames
in lexical order per speaker, office condition and channel in `test_ch_log.txt`.
Pair the 16 kHz clean and replay WAVs by filename. Two speakers and four paths give
64 pairs. Run the default analyzer on each file. Render Compare with pitch 165–255 Hz
and resonance 1175–1300 Hz. Count “toward your band” and “moved inside” as false
progress per available pitch or D4 pair. Count all available pairs in the denominator,
including those with no change text.

These results predate the rule for missing fingerprints. They measure how many
replay paths the acoustic checks alone detected.

| Capture data supplied | Pairs flagged | False progress | Delta texts including steady |
|---|---:|---:|---:|
| None | 0/64 | 8/128 (6.25%) | 128/128 |
| Measured conditions only | 6/64 | 8/128 (6.25%) | 116/128 |
| Measured conditions and known path IDs | 64/64 | 0/128 (0%) | 0/128 |

The last row assigns distinct fingerprints to the clean source and each replay path.
The rate falls below 5% by withholding all cross-setup judgments. Both readings and
dots remain. Acoustic checks alone missed most switches on these untagged uploads.

For a positive control, multiply the Praat pitch tier of the first three clean files
per group by 2^(5/12) and resynthesize by overlap-add. Use the same fingerprint and
Tracking only. Compare reported higher pitch for all 24 pairs. For a natural contrast,
compare neutral and angry RAVDESS speech at normal intensity, statement 1, repetition 1,
for all 24 actors. Of 15 pitch differences reported without capture checks, 12 remained
directional. Six pairs crossed the noise floor or signal-to-noise threshold, including
three of those 15. A shared microphone alone cannot establish comparable levels.

### December 12, 2026 replay with the missing-fingerprint rule

We repeated the 64 Device Recorded VCTK pairs and 24 pitch controls above using
the default `analyze_sound` engine at `c65fcd9ab` with the setup changes and
rendered Compare in jsdom. Python and Compare agreed on all 64 untagged pairs.
For the last row we deliberately supplied matching IDs for different devices to
measure how often the same build would report progress using acoustic checks alone.

| Fingerprints supplied | Changed | Unknown | False progress | Delta texts including steady |
|---|---:|---:|---:|---:|
| Neither | 6/64 | 58/64 | 0/128 | 0/128 |
| Clean source only | 6/64 | 58/64 | 0/128 | 0/128 |
| Different IDs | 64/64 | 0/64 | 0/128 | 0/128 |
| Same ID on different devices | 6/64 | 0/64 | 10/128 | 116/128 |

Acoustic checks still missed 58 switches. Withholding judgments on those pairs
prevented three false progress messages for pitch and seven for formant
dispersion. In Tracking only, acoustic checks alone let Compare report higher
pitch on five replays of unchanged speech.

With matching IDs on each clean recording and its five-semitone resynthesis,
Compare correctly reported higher pitch for 24/24 pairs in Tracking only.
We also rendered Progress in jsdom with the dates set 33 days apart. All
128 untagged pitch and dispersion charts kept both dots and left a gap.
All 48 charts for the pitch controls connected the dots. The playback shortcut
remained on every chart with an unknown or matching setup.

For the 24 RAVDESS actor pairs above, we assigned matching IDs within each
pair. Six pairs triggered noise or signal-to-noise checks, five read as steady,
and 13 showed a pitch direction. All 13 directions agreed with the change in
median voiced pitch from Praat autocorrelation (10 ms step, 75–600 Hz).
Without the acoustic checks, 17 directions appeared and all agreed with Praat.
The checks excluded four of those natural contrasts.
