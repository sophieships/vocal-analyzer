# Resonance scale templates and held-out repeatability

The resonance scale factor (#1477, `engine/resonance_scale.py`) fits a recording's harmonic
levels against envelope templates trained on many speakers. This page covers the command that
trains the packaged set, `src/vocal_analyzer/engine/artifacts/resonance_scale_templates_v1.json`,
and the command that measures how far the scale moves between recordings of one held-out speaker.
The estimator itself is described in
[docs/design/measurement-methods.md](../docs/design/measurement-methods.md).

## Training

```sh
make bench-resonance-scale-train RESONANCE_SCALE_ARGS="--workers 6"
```

- **Corpus**: LibriSpeech dev-clean (openslr.org/12, CC BY 4.0), 40 speakers. The archive is
  downloaded to `benchmarks/.cache/downloads/` and its FLAC files are extracted under
  `benchmarks/.cache/corpus/librispeech/dev-clean/`. Each speaker contributes at most 60
  utterances, evenly spaced in file-name order (`benchmarks/resonance_scale/corpus.py`).
- **Frames** (`frames.py`): every usable voiced frame of each utterance, from a 10 ms pitch
  track with adaptive bounds, read by the engine's own `voiced_harmonic_frames` without its
  6,000-frame cap. Each speaker's frames are cached in
  `benchmarks/.cache/resonance_scale/harmonic-frames-v1/<split>/<speaker>.npz`, so a rerun or
  a run resumed after a crash extracts only missing speakers. Remove that directory after a
  change to the engine's frame extraction.
- **Training** (`train.py`): 8,000 frames drawn from each speaker with seed 0 (320,000
  frames), 64 templates, 20 iterations, seed 0. The module docstring describes the iteration.
  The frame cost is the engine's `frame_costs`, so training and analysis score a template the
  same way.
- **Output**: the artifact at `--out` (the packaged path by default), with the provenance of
  the run: corpus, licence, speakers, frames, iterations, seed and trainer. The trained
  templates and each speaker's shift are also saved as
  `benchmarks/.artifacts/resonance-scale/templates-dev-clean-k64.npz`. `--out PATH` writes
  the artifact elsewhere, to compare it with the packaged one before replacing it.
- A new template set changes the numbers and needs the `resonance_scale.*` method versions
  bumped (`engine/method_versions.py`).

## Held-out repeatability

```sh
make bench-resonance-scale-heldout HELDOUT_ARGS="--workers 6" NO_CHANGE_ARGS="--workers 6"
```

- **Groups** (`heldout.py`): LibriSpeech test-clean, 40 speakers the templates never saw.
  Per speaker, the utterances with at least 100 usable voiced frames are shuffled with one
  generator (seed 0) over all speakers in name order, the first 24 are kept and cut into
  consecutive runs of 2, 4 and 8. Each run is written end to end as one WAV under
  `benchmarks/.cache/no_change/concat/`. The groups go to
  `benchmarks/.artifacts/resonance-scale/heldout-groups.json`, one stratum per run length.
- **Statistics**: the second step runs the no-change harness
  ([NO_CHANGE.md](NO_CHANGE.md)) on those strata only. Its `resonance_scale` and
  `formant_dispersion_log` rows are 100 times the natural log of the value, so the SEM reads
  as a percentage. Output: `benchmarks/.artifacts/resonance-scale/heldout.json` and
  `heldout.md` beside it.

## Result

One run of `make bench-resonance-scale-heldout` with the packaged templates of b85a4eb77 (the
file `make bench-resonance-scale-train` writes), macOS arm64. At 2 utterances 21 of 480 runs
have no estimate, so 459 enter the scale's row. The intervals are the harness's 95 % speaker
bootstrap.

| Utterances | Median usable voiced | Scale SEM | Scale MDC95 | Dispersion SEM | Dispersion MDC95 |
|---|---|---|---|---|---|
| 2 | 7.6 s | 2.30 % (1.76 to 2.88) | 6.4 % | 6.27 % | 17.4 % |
| 4 | 15.1 s | 1.40 % (1.15 to 1.64) | 3.9 % | 4.85 % | 13.4 % |
| 8 | 31.6 s | 0.95 % (0.74 to 1.13) | 2.6 % | 3.78 % | 10.5 % |

The same run on the file the #1477 prototype trained gave 2.29 %, 1.39 % and 0.94 %. Between
the two files a recording's scale moves by 0.03 % in the median and 0.15 % at the 95th
percentile (819 single utterances); 3 utterances with about 4 s of voiced speech move by more
than 1 %, the largest by 5.2 %, each inside its own reported interval.

MDC95 = 1.96 · √2 · SEM is the difference that two recordings of an unchanged voice exceed
5 % of the time. A true change equal to MDC95 is detected, that is gives a pair difference
beyond MDC95, only about half the time. To be detected with 80 % probability a change must be
(1.96 + 0.84) · √2 · SEM, which is 1.43 × MDC95: for the scale 9.1 %, 5.5 % and 3.7 % at 8, 15
and 32 s voiced. A true 5 % change in the scale is detected with probability about 34 %, 71 %
and 96 % at those lengths.
