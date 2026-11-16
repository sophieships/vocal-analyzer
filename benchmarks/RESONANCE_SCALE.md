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
  utterances: every ⌊n / 60⌋-th of its n files in file-name order, the first 60 of those, so a
  speaker with fewer than 120 files gives its first 60 (`benchmarks/resonance_scale/corpus.py`).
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
and 96 % at those lengths. These are two-sided normal approximations for a change of 5 in
100 × natural log; a ratio of 1.05 is 4.88 and gives 32.3 %, 69.3 % and 95.5 %.

## Limits measured on 15 Nov 2026

One run each with one-off scripts on the templates of b85a4eb77; #1521 turns them into
benchmarks here. Changes are in 100 × natural log.

**Sound variety.** `template_variety` is the effective number of templates the frames use.

| Material | Variety | What the scale does |
|---|---|---|
| Read speech, 819 held-out utterances | 16.6–53.8 | the result above |
| Synthetic tube sentences, 7 voices | 8.0–11.8 | tract-length ratios read within 5 % |
| Six static synthetic vowels in sequence | 2.2–5.2 | a ±20 % formant change reads +16.6 % and −9.5 %; F0 from 140 to 70 Hz moves the scale −2.9 %, to 550 Hz +14.2 %; a −6 dB per octave source tilt −3.1 % |
| One sustained synthetic vowel | 1.0 | two vowels of one voice read 17.7 % apart, each with an interval of zero width |

The engine gives no estimate under a variety of 6.5 (`too_little_sound_variety`), halfway
between the highest value that read wrong and the lowest that read right. Between 6.5 and
16.6 only the tube sentences have been tested.

**Narrow content above the limit.** For each of the 40 held-out speakers, the fit was
restricted to the frames whose best template is among m templates chosen at random (12 draws
per m, 300 frames or more) and compared with random frame subsets of the same size. The 95th
percentile of the absolute change from the speaker's full fit:

| m | Median frames | Restricted | Random subset |
|---|---|---|---|
| 1 | 410 | 21.6 (12.3 without two fits the engine withholds as out of range) | 1.0 |
| 2 | 451 | 14.4 | 1.4 |
| 4 | 619 | 7.8 | 1.2 |
| 8 | 1,133 | 5.8 | 0.9 |
| 16 | 2,318 | 3.1 | 0.5 |
| 32 | 4,777 | 1.8 | 0.3 |

The variety of a restricted fit does not follow this (fits with a variety of 10 to 20 have a
95th percentile of 8), because a fit that moves reassigns its frames to other templates. A
recording of a few speech sounds can therefore pass the variety limit and read several
percent off. The restricted frames also come from fewer stretches of speech than a random
subset of the same size, so the table shows the two effects together.

**Above the limit, on synthetic voices.** A voice of 80 five-resonance filters with
transitions, prosody and vibrato has a variety of 16 to 22. Its formant ratios of 0.80, 0.90,
0.95, 1.05, 1.10 and 1.20 read 0.827, 0.920, 0.965, 1.028, 1.082 and 1.193, each within the
two recordings' intervals. Twelve static filters (variety 8 to 9) read a ratio of 1.50 as 1.44,
outside the intervals. The breathy tube sentences (variety 7 to 11) read a 17 cm and a 14 cm
tract in the wrong order. The interval is the spread of the fit over the recording's frames;
it does not contain these errors, or those from noise and channel below.

**Channel.** The suite's CMU ARCTIC sentence played twice (4.1 s voiced) reads 1.104
[1.095, 1.129]; through an 8th-order low-pass at 4 kHz it reads 1.071 [1.068, 1.077] and at
3.4 kHz 1.032 [0.896, 1.069]. Audio recorded at 8 kHz and resampled to 16 kHz reads 8 % low
on the synthetic voice. Nothing withholds these.

**Noise.** White noise added to one 8-utterance run per held-out speaker (median 32 s
voiced), SNR against the whole file's RMS:

| SNR | Median change | SD | Largest | Interval excludes the clean value |
|---|---|---|---|---|
| 30 dB | −0.05 | 1.19 | 4.14 | 7 of 40 |
| 20 dB | +0.70 | 2.49 | 7.58 | 20 of 40 |
| 10 dB | +2.18 | 8.34 | 39.4 | 22 of 40 |

`fit_rms_db` falls with noise (median 5.53 clean, 4.45 at 20 dB) and does not flag it. The
saved analysis warns below an estimated SNR of 30 dB, on a different SNR definition (voiced
frames against the noise floor).
