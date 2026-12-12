# Probabilistic pitch comparison

Run `make bench-cache-link` in a fresh checkout. For missing inputs, run
`make bench-prob-pitch-cache` once, subject to the [OPENGLOT research terms](OPENGLOT.md).
`make bench-prob-pitch` scores cached audio without downloads and reports incomplete sets
as skipped. Set `VOCAL_ANALYZER_DATA_DIR` and `VOCAL_ANALYZER_CONFIG_DIR` to temporary
directories for these commands. To reproduce the baseline, build the `rust/` sources
from `97f9dce7` with `make rust-develop` and run the current harness with that core.

## Pitch accuracy

On the original PTDB-TUG set, both decoders meet the 2.29% gross pitch error (GPE)
target at a voicing threshold of 0.50. Their GPE is indistinguishable from Praat's
within clip-bootstrap uncertainty. The 95% intervals for GPE minus Praat are
−1.09 to +1.08 percentage points offline and −1.16 to +1.05 streaming. These are
percentile intervals from 2,000 paired resamples of the 54 clips with replacement
(NumPy `default_rng`, seed 1366). Praat has lower GPE on the holdout.

Each cell gives **gross pitch error (%) / octave error (%) / fine MAE (Hz)**.
Before uses the core at `97f9dce7`. Both runs use the same [harness](prob_pitch.py),
16 kHz mono audio and 10 ms hops. Praat uses the saved engine's adaptive bounds.
The last column gives exact offline/streaming F0 agreement after the change, counting
two unvoiced results as equal.

| Set | Praat | Offline before | Offline after | Stream before | Stream after | Equal |
| --- | --- | --- | --- | --- | --- | --- |
| PTDB-TUG EGG (54) | 2.294 / 1.825 / 1.667 | 2.707 / 1.470 / 1.532 | 2.281 / 1.508 / 1.443 | 2.644 / 1.442 / 1.497 | 2.240 / 1.468 / 1.445 | 99.98% |
| High-F0 speech (191 frames) | 0.000 / 0.000 / 2.183 | 0.000 / 0.000 / 1.799 | 0.000 / 0.000 / 1.799 | 0.000 / 0.000 / 1.799 | 0.000 / 0.000 / 1.799 | 100.00% |
| PTDB-TUG holdout (54) | 1.745 / 1.046 / 1.614 | 2.130 / 1.164 / 1.367 | 1.974 / 1.164 / 1.367 | 2.229 / 1.263 / 1.368 | 2.073 / 1.263 / 1.368 | 99.96% |
| High-F0 holdout (150 frames) | 2.027 / 2.027 / 2.380 | 0.000 / 0.000 / 2.018 | 0.000 / 0.000 / 2.018 | 0.000 / 0.000 / 2.018 | 0.000 / 0.000 / 2.018 | 100.00% |
| ARCTIC EGG (30) | 0.127 / 0.022 / 1.337 | 0.056 / 0.023 / 1.377 | 0.023 / 0.023 / 1.377 | 0.056 / 0.023 / 1.376 | 0.023 / 0.023 / 1.377 | 100.00% |
| ARCTIC EGG + white noise, 5 dB SNR (30) | 0.000 / 0.000 / 1.397 | 0.000 / 0.000 / 1.333 | 0.000 / 0.000 / 1.333 | 0.000 / 0.000 / 1.337 | 0.000 / 0.000 / 1.337 | 99.83% |
| SVD EGG (60) | 0.942 / 0.942 / 0.715 | 0.133 / 0.133 / 0.909 | 0.133 / 0.133 / 0.909 | 0.316 / 0.316 / 0.908 | 0.316 / 0.316 / 0.908 | 99.84% |
| vocadito (30) | 2.014 / 1.807 / 0.781 | 1.246 / 1.129 / 0.460 | 1.246 / 1.129 / 0.460 | 1.120 / 1.060 / 0.463 | 1.120 / 1.060 / 0.463 | 99.76% |
| WORLD-resynth (56) | 0.200 / 0.009 / 1.399 | 0.045 / 0.011 / 1.169 | 0.022 / 0.000 / 1.135 | 0.045 / 0.011 / 1.169 | 0.022 / 0.000 / 1.135 | 99.99% |
| OPENGLOT I creaky, noise-free synthetic vowels (84) | 0.000 / 0.000 / 0.003 | 0.000 / 0.000 / 0.001 | 0.000 / 0.000 / 0.001 | 0.000 / 0.000 / 0.001 | 0.000 / 0.000 / 0.001 | 100.00% |
| OPENGLOT I breathy, noise-free synthetic vowels (84) | 0.000 / 0.000 / 0.008 | 0.000 / 0.000 / 0.001 | 0.000 / 0.000 / 0.001 | 0.000 / 0.000 / 0.001 | 0.000 / 0.000 / 0.001 | 100.00% |

## Voicing

Each cell gives **missed voicing (%) / false voicing (%) / voicing agreement (%)**.
The denominators are reference-voiced frames, reference-unvoiced frames and all
scored frames, respectively. A dash means the entire set has no unvoiced reference
frames. The [scorer](pitch_frame_metrics.py) counts an absent class as zero error
when averaging across clips.

| Set | Praat | Offline before | Offline after | Stream before | Stream after |
| --- | --- | --- | --- | --- | --- |
| PTDB-TUG EGG (54) | 16.58 / 3.52 / 91.35 | 17.56 / 5.94 / 89.76 | 17.93 / 4.09 / 90.73 | 17.57 / 5.93 / 89.75 | 17.89 / 4.07 / 90.75 |
| High-F0 speech (191 frames) | 0.00 / — / 100.00 | 0.00 / — / 100.00 | 0.00 / — / 100.00 | 0.00 / — / 100.00 | 0.00 / — / 100.00 |
| PTDB-TUG holdout (54) | 18.23 / 2.92 / 91.01 | 20.24 / 4.58 / 89.45 | 20.34 / 3.29 / 90.29 | 20.22 / 4.64 / 89.41 | 20.33 / 3.30 / 90.29 |
| High-F0 holdout (150 frames) | 1.33 / — / 98.67 | 0.00 / — / 100.00 | 0.00 / — / 100.00 | 0.00 / — / 100.00 | 0.00 / — / 100.00 |
| ARCTIC EGG (30) | 2.04 / 2.93 / 97.54 | 3.92 / 26.23 / 86.18 | 3.86 / 4.94 / 95.52 | 3.85 / 26.23 / 86.22 | 3.86 / 4.94 / 95.52 |
| ARCTIC EGG + white noise, 5 dB SNR (30) | 11.43 / 0.57 / 92.54 | 23.81 / 0.25 / 84.86 | 23.81 / 0.04 / 84.97 | 23.78 / 0.25 / 84.89 | 23.78 / 0.04 / 85.00 |
| SVD EGG (60) | 0.01 / 1.67 / 99.96 | 0.20 / 1.67 / 99.77 | 0.20 / 1.67 / 99.77 | 0.17 / 1.67 / 99.80 | 0.17 / 1.67 / 99.80 |
| vocadito (30) | 4.48 / 15.55 / 91.70 | 0.37 / 30.56 / 89.35 | 0.37 / 28.10 / 90.40 | 0.37 / 30.58 / 89.34 | 0.37 / 28.08 / 90.41 |
| WORLD-resynth (56) | 16.83 / 2.67 / 85.64 | 9.57 / 6.47 / 91.28 | 10.78 / 2.27 / 90.95 | 9.57 / 6.51 / 91.26 | 10.78 / 2.31 / 90.93 |
| OPENGLOT I creaky, noise-free synthetic vowels (84) | 0.00 / — / 100.00 | 0.00 / — / 100.00 | 0.00 / — / 100.00 | 0.00 / — / 100.00 | 0.00 / — / 100.00 |
| OPENGLOT I breathy, noise-free synthetic vowels (84) | 0.00 / — / 100.00 | 0.00 / — / 100.00 | 0.00 / — / 100.00 | 0.00 / — / 100.00 | 0.00 / — / 100.00 |

On clean ARCTIC, false voicing falls from **26.23% to 4.94%** for both decoders.
Praat still has fewer false positives (2.93%) and misses fewer voiced frames
(2.04% versus 3.86%). At 5 dB SNR, all three methods have zero GPE on mutually
voiced frames. The offline and streaming decoders miss 23.81% and 23.78% of voiced
frames respectively, compared with 11.43% for Praat. Both decoders also miss more
voicing than Praat on both PTDB sets. On vocadito they miss less voicing but
produce more false positives.

## Low-frequency rumble

A 20 Hz sine previously produced a 700 Hz estimate because short lags on the
positive autocorrelation peak around zero scored as pitch periods. Scoring only
lags at or beyond the first zero crossing rejects that sine at the original 0.50
threshold. Strong rumble below 50 Hz can delay the first crossing past a genuine
pitch period, removing its voicing evidence.

On WORLD, offline missed voicing rises from 9.57% to 10.78% while false voicing
falls from 6.47% to 2.27%. Of the reference-voiced frames previously detected,
212 lose voicing. Their median share of spectral power below 50 Hz is 52%, versus
0.018% for the 18,485 frames that retain voicing (mean-removed 50 ms Hann windows,
one-sided FFT, 20 Hz bins). Replacing the live or saved pitch estimator requires
an input high-pass filter near 55 Hz and a repeat of this comparison. These
measurements use unfiltered input.

## Scoring and samples

[Frame metrics](pitch_frame_metrics.py) use mutually voiced frames for GPE (relative
error above 20%) and octave error (ratios 0.45–0.55 or 1.8–2.2). Fine MAE excludes
gross errors. Average rates and errors equally across clips. Drop ambiguous EGG
frames and sample estimates at each reference time by nearest frame within half a hop.

- PTDB uses the original three prompts per speaker for F02–F10 and M02–M10 to
  diagnose the gap. The holdout uses three disjoint prompts from each of those same
  speakers. On 16 kHz laryngograph audio,
  sample cross-correlation at autocorrelation times, both at 60–600 Hz. Require
  agreement within 50 cents or two unvoiced readings. The high-F0 rows pool frames
  at or above 250 Hz corroborated by [closure-based EGG F0](egg_f0.py) from
  10 and 13 clips respectively.
- Both ARCTIC conditions use the same committed EGG tracks. The noisy condition
  adds white Gaussian noise to the 16 kHz microphone signal at 5 dB SNR relative
  to each whole clip's mean power. One NumPy `default_rng(42)` supplies the noise
  in anchor order.
- [SVD](SVD_EGG.md) uses the first 15 sessions
  per sex with both high and low-high-low /a/ in the session list.
- Sample vocadito corrected contours (excerpts 11–40) and imposed WORLD contours at
  each estimator's frame times. For [OPENGLOT I](https://doi.org/10.1016/j.specom.2019.01.005)
  synthetic vowels, compare pressure estimates with the measured glottal-flow fundamental
  at each output time. These noise-free vowels cover six vowels and 14 pitch settings.
  Median clip HNR is about 91 dB for creaky and 97 dB for breathy phonation
  (median of each clip's Praat cross-correlation HNR frames at 16 kHz, 75 Hz floor).
  The labels describe synthetic phonation. Use the noisy ARCTIC row to assess
  low-SNR speech.

## Streaming timing and agreement

The [realtime contract](../../docs/design/realtime-feedback.md) specifies a 20 ms
packet cadence. A 50 ms window and ten hops of lookahead require 150 ms of input.
Starting with the eighth packet, every full packet delivers two frames 10 ms
apart. Frame-center latency is **125 or 135 ms** before compute time. The 100 ms lookahead alone
exceeds the contract wording “may lag by the estimator window” (50 ms here),
which must be reconciled before this tracker replaces the live pitch estimator.

Replay of the bundled sample on an Apple M2 Max used 515 complete packets per
rate. Timing includes packet accumulation, queueing and measured PyO3 calls
through frame return. It excludes device, transport, UI, the final partial
packet and end-of-stream flush time.

| Rate | First output | Frame center to return p95 | Push p95 |
| --- | --- | --- | --- |
| 16 kHz | 160.135 ms | 135.140 ms | 0.143 ms |
| 48 kHz | 160.405 ms | 135.405 ms | 0.406 ms |

Both decoders share observations and transition costs. After flush their timestamps
and frame counts match. Streaming commits with 100 ms of future context, so later
audio can still change the offline path. Native and WASM streaming must agree bit for bit.
