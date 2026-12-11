# No-change repeatability

`make bench-no-change` measures how far the metrics listed in `METRICS` in
`benchmarks/no_change.py` move between recordings of a voice that did not change. Each estimator change can report the minimal detectable change
(MDC95) it leaves beside its accuracy. The harness reports; it gates nothing. The project's
change rule: a metric changed when the difference exceeds how far the same passage varies
between days for the same voice on the same setup. Compare applies the 3.7 s and 48 s
same-session MDC95 values as interim floors for pitch and formant dispersion
([`docs/validation.md`](../docs/validation.md#no-change-repeatability)); multi-day strata remain
unmeasured.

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
- All three corpora are read speech recorded in one session per speaker. Day-to-day and
  device-to-device variation adds to these numbers; measuring it needs a `--groups-json` stratum
  of recordings made on different days, or of recordings made on different devices under the
  same conditions.
