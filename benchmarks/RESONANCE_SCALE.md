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

## Checks with known changes

```sh
make bench-resonance-scale-checks CHECKS_ARGS="--workers 4"
```

`--speakers N` runs the first N speakers only; `--checks formant,pitch,breathy,noise,channel,content`
runs a subset. The target first builds the held-out groups as the held-out step does (cached), then
runs `benchmarks/resonance_scale/checks.py`; the WORLD checks need `pyworld` from the `pitch-bench`
group, which the target installs.

- **Material**: for each of the 40 held-out test-clean speakers, the first of its three
  8-utterance runs (median 32 s voiced). Every recording is measured the way the analyzer
  measures it: preprocessed, an adaptive pitch track, `measure_resonance_scale` on that track,
  and `estimate_snr_db` on the track's voiced frames (the SNR the analysis saves). Changes are
  100 × the natural log of the scale after over the scale before.
- **WORLD**: Harvest F0 (60–600 Hz), CheapTrick envelope and D4C aperiodicity at 16 kHz with
  5 ms frames, through `benchmarks/validation/world_resynth.py`. The baseline of the formant,
  pitch and breathiness checks is the unchanged resynthesis, so effects of the vocoder itself
  cancel; the formant check also reports the change from the original recording to that
  resynthesis.
- **Cache**: one JSON per speaker and condition under
  `benchmarks/.cache/resonance_scale/checks-v1/<key>/`, where the key is the no-change harness's
  `analysis_method_key` (method versions and the bytes of every packaged artifact, so new
  templates start a fresh directory). A rerun or a run resumed after a crash measures only what
  is missing. A change to a check's own manipulation or measurement needs `CHECKS_DIR` in
  `checks.py` moved to a new version or the directory removed. Each speaker is one process-pool
  job.
- **Output**: `benchmarks/.artifacts/resonance-scale/checks/checks.json` (every reading and the
  summary tables) and `checks.md` beside it (the tables below).

The checks:

1. **Known formant change.** The envelope of every frame is resampled along frequency by
   ratios 0.80, 0.90, 0.95, 1.00, 1.05, 1.10 and 1.20, linearly in log power, so a peak at f
   moves to r·f; F0 and aperiodicity are unchanged. For r below 1 the frequencies that would
   read the envelope above 8 kHz hold its value at 8 kHz: at 0.80 the top 1.6 kHz is flat, all
   of it above the 5.5 kHz the fit uses. For r above 1 the source above 8/r kHz moves past
   8 kHz and is dropped. Per ratio: the spread of the change, how often the ratio range the two intervals
   allow (after's low over before's high, to after's high over before's low) holds the true
   ratio, and per speaker the least-squares slope, with intercept, of the measured on the true
   change through all seven ratios.
2. **Pitch change, envelope fixed.** WORLD F0 multiplied by 0.5, 0.75, 1.5 and 2.0; envelope
   and aperiodicity unchanged. The imposed median F0 of each file is recorded so the changes can
   be read by absolute pitch, in bands below 150, 150–300, 300–450 and from 450 Hz.
3. **Breathier source, envelope fixed.** The D4C aperiodicity (0 periodic, 1 noise) of every
   frame and frequency is multiplied by 10^(g/20) and capped at 1, for g = 10 and 20 dB; F0 and
   envelope unchanged. This is a vocoder manipulation of real speech, standing in for real
   breathy speech with a known answer, which the suite lacks; the answer is no change.
4. **Noise.** White Gaussian noise added to the original at 30, 20 and 10 dB below the whole
   file's mean power, with a seed per speaker and level. Per level: the change, how often the
   noisy interval excludes the clean scale, the median of the analysis's own SNR estimate, how
   many files that estimate puts under the 30 dB warning, and the largest change among the
   files it does not.
5. **Channel.** An 8th-order Butterworth low-pass (causal, `scipy.signal.sosfilt`) at 4 kHz and
   at 3.4 kHz, and the original resampled to 8 kHz and back to 16 kHz with Praat's resampler.
   The statistic proposed to flag them uses only the harmonic frames the fit reads: per frame,
   the mean level of the harmonics between 3.6 and 5.5 kHz minus the mean level of those
   between 1 and 3.4 kHz, in dB; the median over frames with harmonics in both bands. Its
   distribution is reported for the original, each noise level and each channel, with the
   threshold that separates the filtered files from the original and noisy ones with the
   fewest errors. The engine does not use it.
6. **Narrow content.** All usable frames of the run (no frame cap) are read once; each frame's
   best template at the full fit is taken from `frame_costs`. For m = 1, 2, 4, 8, 16 and 32, 12
   times per speaker, m of the templates in use are drawn and the fit is restricted to the frames
   assigned to them. A draw is kept when the engine would give that restricted fit an estimate
   (300 frames or more, minimum inside the shift range, variety at least 6.5). Each kept draw is
   compared with two controls of the same frame count: m contiguous time segments of near-equal
   length placed at random, which matches the clustering of a few speech sounds into few
   stretches of time, and frames drawn at random. The table gives the 95th percentile of the
   absolute change from the speaker's full fit in each column.

### Result

Smoke run of 3 speakers (1089, 1188, 121), one run, packaged templates of this branch,
macOS arm64. Replace this subsection with `checks.md` of the full 40-speaker run.

3 speakers, the first 8-utterance run of each. Changes are 100 times the natural log of the ratio; Largest is the largest absolute value.

**Known formant change, from the 1.00 resynthesis**

| Ratio | True | n | Median | SD | Largest | Interval excludes the baseline | Withheld | Intervals cover the ratio |
|---|---|---|---|---|---|---|---|---|
| original to 1.00 | n/a | 3 | 0.30 | 0.22 | 0.31 | 0 | 0 | n/a |
| 0.80 | -22.31 | 2 | -21.18 | 2.73 | 23.11 | 2 | 1 | 1 |
| 0.90 | -10.54 | 3 | -10.62 | 1.18 | 11.12 | 3 | 0 | 2 |
| 0.95 | -5.13 | 3 | -4.80 | 0.44 | 5.17 | 3 | 0 | 3 |
| 1.05 | 4.88 | 3 | 4.58 | 0.36 | 5.07 | 3 | 0 | 3 |
| 1.10 | 9.53 | 3 | 9.04 | 0.35 | 9.64 | 3 | 0 | 3 |
| 1.20 | 18.23 | 3 | 17.91 | 1.63 | 20.67 | 3 | 0 | 3 |

**Slope of measured on true change, per speaker**

| n | Median | Min | Max |
|---|---|---|---|
| 3 | 1.01 | 0.91 | 1.07 |

**F0 scaled, envelope fixed, from the 1.00 resynthesis**

| Factor | Imposed median F0, lowest | Highest | n | Median | SD | Largest | Interval excludes the baseline | Withheld |
|---|---|---|---|---|---|---|---|---|
| 0.5 | 50.30 | 84.60 | 3 | 0.55 | 3.53 | 6.44 | 1 | 0 |
| 0.75 | 75.40 | 126.90 | 3 | 0.44 | 0.58 | 0.94 | 0 | 0 |
| 1.5 | 150.90 | 253.90 | 3 | 0.28 | 0.25 | 0.32 | 0 | 0 |
| 2.0 | 201.10 | 338.50 | 3 | 0.11 | 0.34 | 0.53 | 0 | 0 |

**The same changes by imposed median F0, all factors**

| Imposed median F0 (Hz) | n | Median | SD | Largest | 95th percentile of the absolute change |
|---|---|---|---|---|---|
| 0 to under 150 | 6 | 0.50 | 2.51 | 6.44 | 5.06 |
| 150 to under 300 | 5 | 0.11 | 0.22 | 0.32 | 0.31 |
| 300 to under 450 | 1 | 0.53 | 0.00 | 0.53 | 0.53 |
| 450 and above | 0 | n/a | n/a | n/a | n/a |

**Aperiodicity raised, envelope fixed, from the 1.00 resynthesis**

| Gain (dB) | n | Median | SD | Largest | Interval excludes the baseline | Withheld |
|---|---|---|---|---|---|---|
| 10 | 3 | -0.21 | 0.25 | 0.32 | 0 | 0 |
| 20 | 3 | 0.08 | 0.26 | 0.47 | 0 | 0 |

**White noise, from the original**

| SNR (dB) | n | Median | SD | Largest | Interval excludes the baseline | Withheld | Estimated SNR, median | Warned (estimate under 30 dB) | Largest change unwarned |
|---|---|---|---|---|---|---|---|---|---|
| clean | 3 | 0.00 | 0.00 | 0.00 | 0 | 0 | 37.70 | 0 | 0.00 |
| 30 | 3 | -0.20 | 1.02 | 1.34 | 1 | 0 | 31.20 | 1 | 0.60 |
| 20 | 3 | -0.42 | 2.32 | 3.03 | 1 | 0 | 22.30 | 3 | n/a |
| 10 | 3 | -0.24 | 2.69 | 4.37 | 0 | 0 | 13.10 | 3 | n/a |

**Channel, from the original**

| Channel | n | Median | SD | Largest | Interval excludes the baseline | Withheld |
|---|---|---|---|---|---|---|
| lowpass:4000 | 3 | 0.88 | 6.09 | 7.94 | 3 | 0 |
| lowpass:3400 | 3 | -4.62 | 3.87 | 9.65 | 3 | 0 |
| narrowband:8000 | 2 | -0.59 | 2.75 | 2.53 | 2 | 1 |

**High-band level (dB): harmonics at 3.6 to 5.5 kHz minus those at 1 to 3.4 kHz**

| Recording | n | Min | Median | Max |
|---|---|---|---|---|
| original | 3 | -17.94 | -13.36 | -7.81 |
| snr:30 | 3 | -11.34 | -9.12 | -5.79 |
| snr:20 | 3 | -6.27 | -4.71 | -3.88 |
| snr:10 | 3 | -2.76 | -2.10 | -1.81 |
| lowpass:4000 | 3 | -27.15 | -25.69 | -21.21 |
| lowpass:3400 | 3 | -32.61 | -31.17 | -30.60 |
| narrowband:8000 | 3 | -36.78 | -32.67 | -30.40 |

**Fewest-error threshold, filtered below it, against original and noise**

| Threshold (dB) | Errors |
|---|---|
| -19.58 | 0 |

**Narrow content: absolute change from the speaker's full fit**

| m | Draws | Withheld, too few voiced frames | Withheld, scale out of range | Withheld, too little sound variety | Kept | Median frames | Restricted, n | Restricted, 95th percentile | Contiguous, n | Contiguous, 95th percentile | Random, n | Random, 95th percentile |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 36 | 35 | 0 | 1 | 0 | n/a | 0 | n/a | 0 | n/a | 0 | n/a |
| 2 | 36 | 31 | 0 | 5 | 0 | n/a | 0 | n/a | 0 | n/a | 0 | n/a |
| 4 | 36 | 26 | 0 | 10 | 0 | n/a | 0 | n/a | 0 | n/a | 0 | n/a |
| 8 | 36 | 5 | 0 | 16 | 15 | 446 | 15 | 10.62 | 15 | 2.03 | 15 | 0.66 |
| 16 | 36 | 0 | 0 | 1 | 35 | 1024 | 35 | 2.68 | 35 | 1.05 | 35 | 0.35 |
| 32 | 36 | 0 | 0 | 0 | 36 | 2044 | 36 | 1.04 | 36 | 0.58 | 36 | 0.21 |
