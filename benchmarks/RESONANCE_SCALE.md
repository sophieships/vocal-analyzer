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

One run on 15 Nov 2026, packaged templates of this branch, macOS arm64.

40 speakers, the first 8-utterance run of each. Changes are 100 times the natural log of the ratio; Largest is the largest absolute value.

**Known formant change, from the 1.00 resynthesis**

| Ratio | True | n | Median | SD | Largest | Interval excludes the baseline | Withheld | Intervals cover the ratio |
|---|---|---|---|---|---|---|---|---|
| original to 1.00 | n/a | 40 | 0.23 | 0.50 | 1.84 | 2 | 0 | n/a |
| 0.80 | -22.31 | 36 | -21.12 | 2.88 | 24.82 | 35 | 4 | 25 |
| 0.90 | -10.54 | 40 | -10.05 | 1.26 | 11.59 | 40 | 0 | 36 |
| 0.95 | -5.13 | 40 | -4.79 | 0.63 | 5.62 | 40 | 0 | 40 |
| 1.05 | 4.88 | 40 | 4.68 | 0.77 | 5.97 | 38 | 0 | 40 |
| 1.10 | 9.53 | 40 | 9.16 | 1.30 | 12.23 | 40 | 0 | 36 |
| 1.20 | 18.23 | 40 | 17.81 | 1.86 | 21.74 | 40 | 0 | 35 |

**Slope of measured on true change, per speaker**

| n | Median | Min | Max |
|---|---|---|---|
| 40 | 0.96 | 0.64 | 1.11 |

**F0 scaled, envelope fixed, from the 1.00 resynthesis**

| Factor | Imposed median F0, lowest | Highest | n | Median | SD | Largest | Interval excludes the baseline | Withheld |
|---|---|---|---|---|---|---|---|---|
| 0.5 | 42.70 | 109.60 | 40 | -0.05 | 1.58 | 6.44 | 6 | 0 |
| 0.75 | 64.10 | 164.40 | 40 | -0.13 | 0.58 | 2.07 | 4 | 0 |
| 1.5 | 128.10 | 328.70 | 40 | 0.19 | 0.32 | 0.76 | 0 | 0 |
| 2.0 | 170.90 | 438.30 | 40 | 0.00 | 0.56 | 1.51 | 3 | 0 |

**The same changes by imposed median F0, all factors**

| Imposed median F0 (Hz) | n | Median | SD | Largest | 95th percentile of the absolute change |
|---|---|---|---|---|---|
| 0 to under 150 | 78 | -0.08 | 1.20 | 6.44 | 3.02 |
| 150 to under 300 | 59 | 0.14 | 0.29 | 0.76 | 0.62 |
| 300 to under 450 | 23 | -0.23 | 0.68 | 1.51 | 1.44 |
| 450 and above | 0 | n/a | n/a | n/a | n/a |

**Aperiodicity raised, envelope fixed, from the 1.00 resynthesis**

| Gain (dB) | n | Median | SD | Largest | Interval excludes the baseline | Withheld |
|---|---|---|---|---|---|---|
| 10 | 40 | 0.07 | 0.35 | 1.52 | 1 | 0 |
| 20 | 40 | 0.33 | 0.37 | 1.47 | 0 | 0 |

**White noise, from the original**

| SNR (dB) | n | Median | SD | Largest | Interval excludes the baseline | Withheld | Estimated SNR, median | Warned (estimate under 30 dB) | Largest change unwarned |
|---|---|---|---|---|---|---|---|---|---|
| clean | 40 | 0.00 | 0.00 | 0.00 | 0 | 0 | 40.85 | 6 | 0.00 |
| 30 | 40 | -0.06 | 1.20 | 4.10 | 8 | 0 | 31.55 | 10 | 4.10 |
| 20 | 40 | 0.81 | 2.35 | 7.60 | 19 | 0 | 22.10 | 40 | n/a |
| 10 | 40 | 2.42 | 4.84 | 19.53 | 29 | 0 | 12.95 | 40 | n/a |

**Channel, from the original**

| Channel | n | Median | SD | Largest | Interval excludes the baseline | Withheld |
|---|---|---|---|---|---|---|
| lowpass:4000 | 39 | -2.07 | 3.82 | 9.03 | 33 | 1 |
| lowpass:3400 | 39 | -8.21 | 4.72 | 19.46 | 39 | 1 |
| narrowband:8000 | 34 | -6.93 | 6.04 | 18.74 | 32 | 6 |

**High-band level (dB): harmonics at 3.6 to 5.5 kHz minus those at 1 to 3.4 kHz**

| Recording | n | Min | Median | Max |
|---|---|---|---|---|
| original | 40 | -19.21 | -13.71 | -6.82 |
| snr:30 | 40 | -14.57 | -8.71 | -3.97 |
| snr:20 | 40 | -9.55 | -4.73 | -1.87 |
| snr:10 | 40 | -4.80 | -2.25 | -1.17 |
| lowpass:4000 | 40 | -31.55 | -24.39 | -19.97 |
| lowpass:3400 | 40 | -38.55 | -31.14 | -26.22 |
| narrowband:8000 | 40 | -39.97 | -31.65 | -26.38 |

**Fewest-error threshold, filtered below it, against original and noise**

| Threshold (dB) | Errors |
|---|---|
| -19.59 | 0 |

**Narrow content: absolute change from the speaker's full fit**

| m | Draws | Withheld, too few voiced frames | Withheld, scale out of range | Withheld, too little sound variety | Kept | Median frames | Restricted, n | Restricted, 95th percentile | Contiguous, n | Contiguous, 95th percentile | Random, n | Random, 95th percentile |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 480 | 477 | 0 | 3 | 0 | n/a | 0 | n/a | 0 | n/a | 0 | n/a |
| 2 | 480 | 460 | 1 | 19 | 0 | n/a | 0 | n/a | 0 | n/a | 0 | n/a |
| 4 | 480 | 405 | 0 | 60 | 15 | 397 | 15 | 27.87 | 15 | 5.34 | 15 | 2.98 |
| 8 | 480 | 148 | 0 | 105 | 227 | 446 | 227 | 7.73 | 227 | 3.21 | 227 | 1.64 |
| 16 | 480 | 6 | 0 | 3 | 471 | 769 | 471 | 3.67 | 471 | 2.74 | 471 | 1.09 |
| 32 | 480 | 0 | 0 | 0 | 480 | 1627 | 480 | 2.20 | 480 | 1.42 | 480 | 0.66 |

Reading:

- A known formant change of real speech reads at a median 0.96 of its size. Ten of the 40
  speakers have a slope under 0.90 and two under 0.80; the lowest, 0.64, reads a 5 % change as
  2.7 %.
  The two intervals hold the true ratio in all 80 readings at ±5 %, 72 of 80 at ±10 % and 60 of
  76 at ±20 %.
- With the envelope fixed, a pitch change moves the scale by at most 1.5 % when the imposed
  median F0 is 150 Hz or more, and by 3.0 % at the 95th percentile below 150 Hz. A breathier
  source moves it by at most 1.5 %.
- The saved SNR estimate warns for every file at 20 and 10 dB and for 10 of 40 at 30 dB, where
  an unwarned file changes by up to 4.1 %.
- A low-pass at 3.4 kHz and 8 kHz audio read 8 % and 7 % low in the median. The high-band
  level separates every filtered file from every original and noisy one, by 0.8 dB for the
  4 kHz low-pass and by 7 dB for the other two. Noise raises the level, and a filtered
  recording with added noise is untested.
- Few speech sounds change the scale more than the same amount of speech in few stretches,
  which changes it more than random frames. At m = 8 (median 4.5 s) the 95th percentiles are
  7.7, 3.2 and 1.6 %.
