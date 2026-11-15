# No-change repeatability

`make bench-no-change` measures how far every displayed metric moves between recordings of a
voice that did not change (#1376). Each estimator change can report the minimal detectable change
(MDC95) it leaves beside its accuracy. The harness reports; it gates nothing, and how trends and
Compare use the numbers is a decision open on #1376.

- **Strata** (`benchmarks/no_change_strata.py`). A stratum is a list of groups; a group is one
  speaker's recordings that should measure the same.
  - `same_text_same_session`: RAVDESS speech (Zenodo 1188976, CC-BY-NC-SA-4.0), 24 actors at
    48 kHz, neutral and calm only. A group is (actor, emotion, intensity, statement) and its two
    members are repetitions 1 and 2, so the signed difference is take 2 minus take 1. Neutral has
    normal intensity only; strong calm is its own group. 288 files, 144 groups.
  - `different_text_same_session`: one speaker's different sentences. PTDB-TUG (the 400 rows of
    the expansion study, 20 per speaker, 10 women and 10 men, 48 kHz, ODbL-1.0) and CMU ARCTIC
    `arctic_a0001`–`a0032` for bdl, clb, jmk, rms and slt (16 kHz).
  - `duration_k1`, `duration_k2`, `duration_k4`, `duration_k8`: each speaker's stratum-2
    sentences shuffled with a seeded draw and cut into disjoint runs of k, each run written end to
    end as one WAV. No sentence repeats inside a run or across runs of one k; leftovers are unused.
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
  file's numeric fields; the method key hashes the default `AnalysisConfig` and the method
  versions the analysis can stamp. A rerun or a run resumed after a crash analyses only new
  files. An engine change that leaves the method versions alone needs the cache removed.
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
- **Downloads**: RAVDESS 215 MB, CMU ARCTIC about 90 MB per speaker, PTDB-TUG about 1.5 MB per
  row (the expansion study measured 553 MB for 400 rows), under `benchmarks/.cache/`.
