# Probabilistic pitch comparison

Run `make bench-cache-link` in a fresh checkout. For missing inputs, run
`make bench-prob-pitch-cache` once, subject to the [OPENGLOT research terms](OPENGLOT.md).
`make bench-prob-pitch` scores cached audio without downloads and reports incomplete sets
as skipped. Set `VOCAL_ANALYZER_DATA_DIR` and `VOCAL_ANALYZER_CONFIG_DIR` to temporary
directories for these commands. To reproduce the unfiltered run, use
the harness and Rust sources at `3dc99b4f4`. Build with `make rust-develop` before scoring.

## Pitch accuracy

Both filtered decoders meet the 2.29% PTDB-TUG gross pitch error (GPE) target.
The difference from Praat on this set is small and the filter order was selected
on these prompts. Praat retains lower GPE and octave error on the disjoint prompts.
Both decoders retain lower fine MAE on both PTDB sets and zero gross errors in
both high-F0 subsets.

Each cell gives **gross pitch error (%) / octave error (%) / fine MAE (Hz)**.
Before and after use 16 kHz mono audio, 10 ms hops and the same scoring rules.
Praat uses two adaptive passes. The Rust comparison fixes both decoders at 60–700 Hz
and a 0.50 voicing threshold to isolate filtering. Product settings, the saved
adaptive second pass and live room gating can change these results. Equal counts
identical filtered offline and streaming F0 values, including paired unvoiced decisions.

A separate run of the saved adapter with adaptive bounds on these 16 kHz inputs
gave 2.172 / 1.319 / 1.471 on PTDB-TUG and 1.804 / 1.177 / 1.390 on the holdout.

| Set | Praat | Offline before | Offline after | Stream before | Stream after | Equal |
| --- | --- | --- | --- | --- | --- | --- |
| PTDB-TUG EGG (54) | 2.294 / 1.825 / 1.667 | 2.281 / 1.508 / 1.443 | 2.287 / 1.451 / 1.457 | 2.240 / 1.468 / 1.445 | 2.251 / 1.414 / 1.459 | 99.98% |
| High-F0 speech (191 frames) | 0.000 / 0.000 / 2.183 | 0.000 / 0.000 / 1.799 | 0.000 / 0.000 / 1.803 | 0.000 / 0.000 / 1.799 | 0.000 / 0.000 / 1.803 | 100.00% |
| PTDB-TUG holdout (54) | 1.745 / 1.046 / 1.614 | 1.974 / 1.164 / 1.367 | 1.917 / 1.147 / 1.383 | 2.073 / 1.263 / 1.368 | 2.102 / 1.333 / 1.384 | 99.95% |
| High-F0 holdout (150 frames) | 2.027 / 2.027 / 2.380 | 0.000 / 0.000 / 2.018 | 0.000 / 0.000 / 2.025 | 0.000 / 0.000 / 2.018 | 0.000 / 0.000 / 2.025 | 100.00% |
| ARCTIC EGG (30) | 0.127 / 0.022 / 1.337 | 0.023 / 0.023 / 1.377 | 0.079 / 0.079 / 1.403 | 0.023 / 0.023 / 1.377 | 0.079 / 0.079 / 1.403 | 100.00% |
| ARCTIC EGG + white noise, 5 dB SNR (30) | 0.000 / 0.000 / 1.397 | 0.000 / 0.000 / 1.333 | 0.000 / 0.000 / 1.352 | 0.000 / 0.000 / 1.337 | 0.000 / 0.000 / 1.351 | 99.79% |
| SVD EGG (60) | 0.942 / 0.942 / 0.715 | 0.133 / 0.133 / 0.909 | 0.133 / 0.133 / 0.914 | 0.316 / 0.316 / 0.908 | 0.335 / 0.335 / 0.914 | 99.82% |
| vocadito (30) | 2.014 / 1.807 / 0.781 | 1.246 / 1.129 / 0.460 | 1.252 / 1.135 / 0.479 | 1.120 / 1.060 / 0.463 | 1.134 / 1.075 / 0.482 | 99.70% |
| WORLD-resynth (56) | 0.200 / 0.009 / 1.399 | 0.022 / 0.000 / 1.135 | 0.022 / 0.000 / 1.139 | 0.022 / 0.000 / 1.135 | 0.022 / 0.000 / 1.139 | 99.99% |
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
| PTDB-TUG EGG (54) | 16.58 / 3.52 / 91.35 | 17.93 / 4.09 / 90.73 | 17.98 / 4.17 / 90.68 | 17.89 / 4.07 / 90.75 | 17.96 / 4.16 / 90.69 |
| High-F0 speech (191 frames) | 0.00 / — / 100.00 | 0.00 / — / 100.00 | 0.00 / — / 100.00 | 0.00 / — / 100.00 | 0.00 / — / 100.00 |
| PTDB-TUG holdout (54) | 18.23 / 2.92 / 91.01 | 20.34 / 3.29 / 90.29 | 20.25 / 3.28 / 90.32 | 20.33 / 3.30 / 90.29 | 20.24 / 3.30 / 90.31 |
| High-F0 holdout (150 frames) | 1.33 / — / 98.67 | 0.00 / — / 100.00 | 0.00 / — / 100.00 | 0.00 / — / 100.00 | 0.00 / — / 100.00 |
| ARCTIC EGG (30) | 2.04 / 2.93 / 97.54 | 3.86 / 4.94 / 95.52 | 3.99 / 6.81 / 94.70 | 3.86 / 4.94 / 95.52 | 3.99 / 6.81 / 94.70 |
| ARCTIC EGG + white noise, 5 dB SNR (30) | 11.43 / 0.57 / 92.54 | 23.81 / 0.04 / 84.97 | 23.62 / 0.04 / 85.05 | 23.78 / 0.04 / 85.00 | 23.55 / 0.04 / 85.10 |
| SVD EGG (60) | 0.01 / 1.67 / 99.96 | 0.20 / 1.67 / 99.77 | 0.17 / 1.67 / 99.80 | 0.17 / 1.67 / 99.80 | 0.17 / 1.67 / 99.80 |
| vocadito (30) | 4.48 / 15.55 / 91.70 | 0.37 / 28.10 / 90.40 | 0.42 / 28.56 / 90.21 | 0.37 / 28.08 / 90.41 | 0.41 / 28.59 / 90.20 |
| WORLD-resynth (56) | 16.83 / 2.67 / 85.64 | 10.78 / 2.27 / 90.95 | 10.32 / 2.31 / 91.30 | 10.78 / 2.31 / 90.93 | 10.32 / 2.36 / 91.29 |
| OPENGLOT I creaky, noise-free synthetic vowels (84) | 0.00 / — / 100.00 | 0.00 / — / 100.00 | 0.00 / — / 100.00 | 0.00 / — / 100.00 | 0.00 / — / 100.00 |
| OPENGLOT I breathy, noise-free synthetic vowels (84) | 0.00 / — / 100.00 | 0.00 / — / 100.00 | 0.00 / — / 100.00 | 0.00 / — / 100.00 | 0.00 / — / 100.00 |

Clean ARCTIC false voicing increases from 4.94% to 6.81%. At 5 dB SNR
all three methods have zero GPE on mutually voiced frames, but the filtered
decoders miss about twice as many voiced frames as Praat. On vocadito the
decoders miss less voicing and produce more false positives than Praat.

## Low-frequency rumble

Strong sub-50 Hz rumble can delay the first autocorrelation zero crossing
past a genuine period. Removing the crossing test would restore false
ceiling estimates on pure drift. Both decoders now filter the input once
with a causal fourth-order Butterworth high-pass at 55 Hz before framing.
Two second-order sections share state across overlapping windows and chunks.
A single second-order Butterworth at 55 Hz gave 2.301% offline PTDB GPE,
above target. The steeper filter gives 2.287%.

On WORLD both decoders recover 0.46 percentage points of missed voicing
(10.78% to 10.32%). This is a partial recovery of the earlier increase from
9.57% after introducing the crossing test. Offline false voicing rises
from 2.27% to 2.31%, still below the pre-crossing 6.47%.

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
apart. Frame-center latency is **125 or 135 ms** before compute time.
The live packet carries the later frame. Rolling statistics use both.

Replay of the bundled sample on an Apple M2 Max used 515 complete packets per
rate. Timing includes packet accumulation, queueing and measured PyO3 calls
through frame return. Analyzer timing includes default live metrics and JSON
decoding. The smoother reports both frames and the analyzer publishes the later
one. Timings exclude device, transport, UI, partial packets and tail flush.

| Path | Rate | First output | Frame center to return p95 | Push p95 |
| --- | --- | --- | --- | --- |
| Smoother | 16 kHz | 160.166 ms | 135.150 ms | 0.157 ms |
| Analyzer | 16 kHz | 160.194 ms | 125.238 ms | 0.238 ms |
| Smoother | 48 kHz | 160.413 ms | 135.434 ms | 0.443 ms |
| Analyzer | 48 kHz | 160.449 ms | 125.617 ms | 0.617 ms |

Both decoders share observations and transition costs. After flush their timestamps
and frame counts match. Streaming commits with 100 ms of future context, so later
audio can still change the offline path. Native and WASM streaming must agree bit for bit.
