# Resonance scale checks with known changes

These checks measure the resonance scale (#1477, `engine/resonance_scale.py`) on held-out
speech whose formants, pitch, source, noise, channel or content are changed by a known amount
(#1521). The templates and the held-out groups they use are described in
[RESONANCE_SCALE.md](RESONANCE_SCALE.md).

## Running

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
  100 × the natural log of the scale after over the scale before. A recording with at least
  300 usable frames also keeps its cost curve: the sum over frames of the engine's
  `frame_costs` at each of the 49 shifts, whose minimum, refined with a parabola, gives the
  scale. It is kept when the
  scale is withheld too. When the engine withholds the scale for a competing minimum
  (`competing_scale_minimum`), the record also keeps `unruled`: the engine's fit of the same
  frames with that rule off (`fit_resonance_scale(..., min_margin=0.0)`).
- **WORLD**: Harvest F0 (60–600 Hz), CheapTrick envelope and D4C aperiodicity at 16 kHz with
  5 ms frames, through `benchmarks/validation/world_resynth.py`. The baseline of the formant,
  pitch and breathiness checks is the unchanged resynthesis, so effects of the vocoder itself
  cancel; the formant check also reports the change from the original recording to that
  resynthesis.
- **Cache**: one JSON per speaker and condition under
  `benchmarks/.cache/resonance_scale/checks-v4/<key>/`, where the key is the no-change harness's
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
   change through the ratios that have a reading. The range is wider than either 95 % interval
   and has no nominal coverage of its own.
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
   times per speaker, m of the templates in use (all of them when fewer than m are in use) are drawn
   and the fit is restricted to the frames assigned to them. A draw is kept when the engine would give that restricted fit an estimate
   (300 frames or more, minimum inside the shift range, variety at least 6.5, margin at least
   0.3). Each kept draw is
   compared with two controls of the same frame count: m runs of consecutive usable voiced frames
   of near-equal count placed at random, which matches the clustering of a few speech sounds into few
   stretches of time, and frames drawn at random. The table gives the 95th percentile of the
   absolute change from the speaker's full fit in each column. A speaker whose full fit the
   engine withholds, for any reason, has no draws.

### Competing minima of the cost curve

The scale is the arg-min of one summed cost curve over 49 shifts, and on some recordings that
curve has a second minimum of nearly equal cost some 20 bins away (#1526). The formant check
reports how often that happens and what a rule withholding such a reading would remove. Since
#1526 the engine withholds a scale whose curve has a margin under 0.3
(`competing_scale_minimum`). The local minima, the competitor, the depth and the margin are
defined in [docs/design/resonance-scale.md](../docs/design/resonance-scale.md)
(`engine/resonance_scale_curve.py`); the competitor's scale is kept per condition in
`checks.json` under `curves`, with the margin and depth.

- **Stored curve**: each cached reading keeps the cost summed over its frames in 32-bit floats,
  which is the curve the engine decides on, and the frame count. The margin comes from that
  sum, so a threshold of 0.3 keeps and withholds the readings the engine does. The depth in
  the tables is the sum's depth divided by the frame count.

Two tables follow the formant tables. The first gives, for the original, the 1.00 resynthesis
and each ratio, how many files have a curve, how many of those have a competitor with a margin
under 0.5, and the median depth; it counts curves whose scale is withheld. The second applies
the rule "withhold when the margin is under T" for T = 0.1, 0.2, 0.3, 0.4 and 0.5 (and no rule)
to the formant readings at ratios other than 1.00. A reading's error is its change from the 1.00
baseline minus the true change, in 100 × natural log; it is wrong when its absolute value is
above 5 and good at 2.5 or less. Per threshold: readings withheld, wrong ones removed, good ones lost, wrong ones left, how
many unaltered originals with a scale it would withhold (they have no known answer, so no
error), and the per-speaker slope refitted on the readings it keeps (count, median, minimum,
how many under 0.80). The rule leaves the 1.00 baseline in place, so every error keeps its
reference. Both tables read each reading the engine withheld for a competing minimum as its
`unruled` fit, so the "none" row is the engine without the rule and the 0.3 row the engine
with it. The other tables count those readings as withheld.

### Local recordings

```sh
uv run --group pitch-bench python -m benchmarks.resonance_scale.checks \
  --recordings PATH [PATH ...] --output-dir DIR --checks formant --workers 4
```

`--recordings` runs the checks on local WAV files in place of the held-out LibriSpeech runs.
Each PATH is a WAV file or a directory searched recursively for `*.wav`. Each file is one
speaker, named after its parent directory, with the file stem added when two files have parents
of the same name; two files that still share a name stop the run. `--output-dir` has no
default here, so results of private recordings go only where the command names. Cached
readings, here and for the held-out runs, are named by the speaker (percent-encoded), the file
stem and the first 12 hex digits of the file's SHA-256, under the same `checks-v4/<key>/`
directory, so an edited file is measured again. Any of `--checks` applies, `content` included; `--speakers N` takes the
first N files in name order.

## Result

One run on 16 Nov 2026 with the engine withholding competing minima, packaged templates of
this branch, macOS arm64. Two runs before that rule (15 and 16 Nov 2026) gave the two
competing-minima tables below unchanged, here and for the local recordings; in the other
tables the rule's readings now count as withheld. The content check draws differ slightly
from those runs because a withheld restricted fit draws no controls.

40 speakers, the first 8-utterance run of each. Changes are 100 times the natural log of the ratio; Largest is the largest absolute value.

**Known formant change, from the 1.00 resynthesis**

| Ratio | True | n | Median | SD | Largest | Interval excludes the baseline | Withheld | Intervals cover the ratio |
|---|---|---|---|---|---|---|---|---|
| original to 1.00 | n/a | 40 | 0.23 | 0.50 | 1.84 | 2 | 0 | n/a |
| 0.80 | -22.31 | 35 | -21.13 | 2.27 | 24.82 | 35 | 5 | 25 |
| 0.90 | -10.54 | 40 | -10.05 | 1.26 | 11.59 | 40 | 0 | 36 |
| 0.95 | -5.13 | 40 | -4.79 | 0.63 | 5.62 | 40 | 0 | 40 |
| 1.05 | 4.88 | 40 | 4.68 | 0.77 | 5.97 | 38 | 0 | 40 |
| 1.10 | 9.53 | 40 | 9.16 | 1.30 | 12.23 | 40 | 0 | 36 |
| 1.20 | 18.23 | 40 | 17.81 | 1.86 | 21.74 | 40 | 0 | 35 |

**Slope of measured on true change, per speaker**

| n | Median | Min | Max |
|---|---|---|---|
| 40 | 0.97 | 0.64 | 1.11 |

**Competing minima of the cost curve, formant check**

| Ratio | Curves | Competitor with margin under 0.5 | Median depth |
|---|---|---|---|
| original | 40 | 1 | 14.42 |
| 1.00 | 40 | 1 | 15.25 |
| 0.80 | 40 | 3 | 11.93 |
| 0.90 | 40 | 1 | 13.09 |
| 0.95 | 40 | 1 | 14.25 |
| 1.05 | 40 | 0 | 15.23 |
| 1.10 | 40 | 1 | 12.48 |
| 1.20 | 40 | 3 | 11.73 |

**Withholding a formant reading when its margin is under a threshold; wrong is an absolute error over 5, good one of 2.5 or less**

| Threshold | Withheld | Wrong removed | Good lost | Wrong left | Originals withheld | Slopes, n | Slope, median | Slope, min | Slopes under 0.80 |
|---|---|---|---|---|---|---|---|---|---|
| none | 0 | 0 | 0 | 6 | 0 | 40 | 0.96 | 0.64 | 2 |
| 0.10 | 1 | 1 | 0 | 5 | 0 | 40 | 0.97 | 0.64 | 2 |
| 0.20 | 1 | 1 | 0 | 5 | 0 | 40 | 0.97 | 0.64 | 2 |
| 0.30 | 1 | 1 | 0 | 5 | 0 | 40 | 0.97 | 0.64 | 2 |
| 0.40 | 1 | 1 | 0 | 5 | 0 | 40 | 0.97 | 0.64 | 2 |
| 0.50 | 7 | 1 | 5 | 5 | 1 | 40 | 0.96 | 0.64 | 2 |

**F0 scaled, envelope fixed, from the 1.00 resynthesis**

| Factor | Imposed median F0, lowest | Highest | n | Median | SD | Largest | Interval excludes the baseline | Withheld |
|---|---|---|---|---|---|---|---|---|
| 0.5 | 42.70 | 109.60 | 40 | -0.05 | 1.58 | 6.44 | 6 | 0 |
| 0.75 | 64.10 | 164.40 | 40 | -0.13 | 0.58 | 2.07 | 4 | 0 |
| 1.5 | 128.10 | 328.70 | 40 | 0.19 | 0.32 | 0.76 | 0 | 0 |
| 2.0 | 170.90 | 438.30 | 39 | 0.01 | 0.54 | 1.51 | 3 | 1 |

**The same changes by imposed median F0, all factors**

| Imposed median F0 (Hz) | n | Median | SD | Largest | 95th percentile of the absolute change |
|---|---|---|---|---|---|
| 0 to under 150 | 78 | -0.08 | 1.20 | 6.44 | 3.02 |
| 150 to under 300 | 59 | 0.14 | 0.29 | 0.76 | 0.62 |
| 300 to under 450 | 22 | -0.21 | 0.67 | 1.51 | 1.44 |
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
| 20 | 38 | 0.71 | 2.36 | 7.60 | 19 | 2 | 22.10 | 40 | n/a |
| 10 | 32 | 2.44 | 5.05 | 19.53 | 26 | 8 | 12.95 | 40 | n/a |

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

| m | Draws | Withheld, too few voiced frames | Withheld, scale out of range | Withheld, too little sound variety | Withheld, competing scale minimum | Kept | Median frames | Restricted, n | Restricted, 95th percentile | Contiguous, n | Contiguous, 95th percentile | Random, n | Random, 95th percentile |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 480 | 477 | 0 | 3 | 0 | 0 | n/a | 0 | n/a | 0 | n/a | 0 | n/a |
| 2 | 480 | 460 | 1 | 19 | 0 | 0 | n/a | 0 | n/a | 0 | n/a | 0 | n/a |
| 4 | 480 | 406 | 0 | 59 | 4 | 11 | 375 | 11 | 15.94 | 9 | 1.86 | 10 | 1.67 |
| 8 | 480 | 145 | 0 | 108 | 23 | 204 | 444 | 204 | 4.77 | 203 | 3.26 | 203 | 1.35 |
| 16 | 480 | 7 | 0 | 4 | 9 | 460 | 758 | 460 | 3.67 | 458 | 2.57 | 459 | 1.10 |
| 32 | 480 | 0 | 0 | 0 | 1 | 479 | 1586 | 479 | 2.03 | 477 | 1.51 | 479 | 0.63 |

**Local recordings of one speaker (`--recordings`, 23 files, not distributed)**

Twenty-one of the 23 have a curve; 17 have a scale without the rule (0.75 to 0.96; median F0
120 to 183 Hz) and 15 with it. With the rule:

| Ratio | True | n | Median | SD | Largest |
|---|---|---|---|---|---|
| 0.80 | -22.31 | 7 | -17.76 | 13.18 | 24.64 |
| 0.90 | -10.54 | 12 | -10.12 | 9.92 | 20.94 |
| 0.95 | -5.13 | 11 | -4.76 | 1.26 | 5.49 |
| 1.05 | 4.88 | 13 | 4.55 | 0.84 | 5.53 |
| 1.10 | 9.53 | 14 | 8.93 | 1.47 | 12.01 |
| 1.20 | 18.23 | 12 | 18.01 | 1.80 | 19.73 |

| Threshold | Withheld | Wrong removed | Good lost | Wrong left | Originals withheld | Slopes, n | Slope, median | Slope, min | Slopes under 0.80 |
|---|---|---|---|---|---|---|---|---|---|
| none | 0 | 0 | 0 | 14 | 0 | 17 | 0.79 | -0.06 | 9 |
| 0.10 | 8 | 3 | 2 | 11 | 0 | 17 | 0.89 | 0.00 | 8 |
| 0.20 | 15 | 6 | 4 | 8 | 1 | 16 | 0.97 | 0.00 | 6 |
| 0.30 | 21 | 7 | 7 | 7 | 2 | 16 | 0.97 | 0.00 | 5 |
| 0.40 | 28 | 7 | 11 | 7 | 2 | 16 | 0.97 | 0.00 | 5 |
| 0.50 | 32 | 8 | 14 | 6 | 4 | 16 | 0.97 | -0.02 | 5 |

A competitor with a margin under 0.5 is on 6 of the 21 unaltered curves, against 1 of 40 for
the held-out speakers, and the median depth is 8.99 against 14.42.

Reading:

- A known formant change of real speech reads at a median 0.97 of its size. Nine of the 40
  speakers have a slope under 0.90 and two under 0.80; the lowest, 0.64, reads −5 % as −2.9 %
  and +5 % as +2.5 %. Five speakers have no reading at 0.80. The compression is in the fit:
  for the two lowest speakers the reviewer's LPC measurement of the stimuli gives slopes of
  0.94 and 1.00, warped envelope levels given to the fit without synthesis give 0.66 and 0.72,
  and a fit restricted to 4 kHz gives 0.85 and 1.14 (one run each).
  The two intervals hold the true ratio in all 80 readings at ±5 %, 72 of 80 at ±10 % and 60 of
  75 at ±20 %.
- A second minimum decides few readings of the held-out speakers and many of the local
  speaker's. For the 40 speakers a margin threshold from 0.1 to 0.4 withholds one reading of
  236, a wrong one (+12.2), and no original. For the local speaker a threshold of 0.3 withholds
  21 of 94 readings: 7 of the 14 wrong ones and 7 of the 61 good ones, and 2 of 17 originals.
  The 7 wrong readings it leaves have margins of 0.43 to 1.00: a lowered envelope read 24 to
  32 high in three readings of two recordings, and four readings are off by 5 to 11. A raised
  envelope reads within 5 in 49 of the 50 local readings. No margin threshold separates the
  wrong readings of this speaker; thresholds up to 0.4 lose no good reading of the 40. The 40
  speakers do not tell 0.1, 0.2, 0.3 and 0.4 apart (the one reading they withhold has a margin
  of 0.004, and competitor distances of 6, 8 and 12 bins give the same table), so a threshold
  in that range is shown to cost nothing on them and is not calibrated by them. The statistic
  sees strict minima only: it keeps a curve whose second-best region is a shoulder, and one
  very high cost elsewhere on the curve lowers the margin of every curve that has a competing
  minimum (a curve without one keeps a margin of 1.0).
- With the envelope fixed, a pitch change moves the scale by at most 1.5 % when the imposed
  median F0 is 150 to 438 Hz, the highest tested, and by 3.0 % at the 95th percentile below 150 Hz. A breathier
  source moves it by at most 1.5 %.
- The saved SNR estimate warns for every file at 20 and 10 dB and for 10 of 40 at 30 dB, where
  an unwarned file changes by up to 4.1 %. The second-minimum rule withholds 2 of the 40
  readings at 20 dB and 8 at 10 dB.
- A low-pass at 3.4 kHz and 8 kHz audio read 8 % and 7 % low in the median. The high-band
  level separates every filtered file from every original and noisy one, by 0.8 dB for the
  4 kHz low-pass and by 7 dB for the other two. It is not a withholding rule: with noise at 30
  or 20 dB added after the 3.4 kHz filter, all six speakers the reviewer tested read above
  −19.6 dB with scale errors up to −12.7, four of them above the SNR warning at 30 dB, and one
  unaltered test-clean utterance reads −23.9 dB.
- Few speech sounds change the scale more than the same amount of speech in few stretches,
  which changes it more than random frames. At m = 8 (median 4.4 s) the 95th percentiles are
  4.8, 3.3 and 1.4 %. The rule withholds 23 of the 227 restricted fits at m = 8 that had a
  scale without it, when the first of those percentiles was 7.7 %.
