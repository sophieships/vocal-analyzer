# Probabilistic pitch comparison

Run `make bench-cache-link` in a fresh checkout. For missing inputs, run
`make bench-prob-pitch-cache` once, subject to the [OPENGLOT research terms](OPENGLOT.md).
`make bench-prob-pitch` scores cached audio without downloads and reports incomplete sets
as skipped. Set `VOCAL_ANALYZER_DATA_DIR` and `VOCAL_ANALYZER_CONFIG_DIR` to temporary
directories for these commands. Run the scoring target at `798d9354` for the baseline.

## Results

Each cell gives **gross pitch error (%) / octave error (%) / fine MAE (Hz)**.
Before uses the core at `97f9dce7`. Both runs use the same [harness](prob_pitch.py),
16 kHz mono audio and 10 ms hops. Praat uses the saved engine's adaptive bounds.
The last column gives exact offline/streaming F0 agreement after the change, counting
two unvoiced results as equal.

| Set | Praat | Offline before | Offline after | Stream before | Stream after | Equal |
| --- | --- | --- | --- | --- | --- | --- |
| PTDB-TUG EGG (54) | 2.294 / 1.825 / 1.667 | 2.707 / 1.470 / 1.532 | 2.230 / 1.457 / 1.444 | 2.644 / 1.442 / 1.497 | 2.215 / 1.442 / 1.443 | 99.98% |
| PTDB-TUG holdout (54) | 1.745 / 1.046 / 1.614 | 2.130 / 1.164 / 1.367 | 1.902 / 1.110 / 1.362 | 2.229 / 1.263 / 1.368 | 1.990 / 1.198 / 1.363 | 99.97% |
| High-F0 speech (191 frames) | 0 / 0 / 2.183 | 0 / 0 / 1.799 | 0 / 0 / 1.799 | 0 / 0 / 1.799 | 0 / 0 / 1.799 | 100% |
| High-F0 holdout (150 frames) | 2.027 / 2.027 / 2.380 | 0 / 0 / 2.018 | 0 / 0 / 2.018 | 0 / 0 / 2.018 | 0 / 0 / 2.018 | 100% |
| ARCTIC EGG (30) | 0.127 / 0.022 / 1.337 | 0.056 / 0.023 / 1.377 | 0.023 / 0.023 / 1.371 | 0.056 / 0.023 / 1.376 | 0.023 / 0.023 / 1.371 | 99.98% |
| SVD EGG (60) | 0.942 / 0.942 / 0.715 | 0.133 / 0.133 / 0.909 | 0.133 / 0.133 / 0.909 | 0.316 / 0.316 / 0.908 | 0.316 / 0.316 / 0.908 | 99.84% |
| vocadito (30) | 2.014 / 1.807 / 0.781 | 1.246 / 1.129 / 0.460 | 1.249 / 1.132 / 0.460 | 1.120 / 1.060 / 0.463 | 1.125 / 1.065 / 0.461 | 99.75% |
| WORLD-resynth (56) | 0.200 / 0.009 / 1.399 | 0.045 / 0.011 / 1.169 | 0.022 / 0 / 1.123 | 0.045 / 0.011 / 1.169 | 0.022 / 0 / 1.123 | 99.99% |
| OPENGLOT I creaky (84) | 0 / 0 / 0.003 | 0 / 0 / 0.001 | 0 / 0 / 0.001 | 0 / 0 / 0.001 | 0 / 0 / 0.001 | 100% |
| OPENGLOT I breathy (84) | 0 / 0 / 0.008 | 0 / 0 / 0.001 | 0 / 0 / 0.001 | 0 / 0 / 0.001 | 0 / 0 / 0.001 | 100% |

Slow drift could score as a short period on the positive autocorrelation peak around zero
lag. A 20 Hz sine produced 700 Hz throughout. Scoring periodicity only after the first
zero crossing and raising the unvoiced score from 0.50 to 0.51 eliminated that error.
On the original PTDB set, offline false voicing fell from 5.94% to 4.01%, missed voicing
rose from 17.56% to 18.33%, and voicing agreement rose from 89.76% to 90.72%.
Both decoders beat the original 2.29% GPE target. Praat had lower GPE on the additional
holdout. Singing GPE rose by 0.003 percentage points offline and 0.005 streaming.
On WORLD, offline missed voicing rose from 9.57% to 10.94% while false voicing fell
from 6.47% to 2.14%.

## Scoring and samples

[Frame metrics](pitch_frame_metrics.py) use mutually voiced frames for GPE (relative
error above 20%) and octave error (ratios 0.45–0.55 or 1.8–2.2). Fine MAE excludes
gross errors. Average rates and errors equally across clips. Drop ambiguous EGG
frames and sample estimates at each reference time by nearest frame within half a hop.

- PTDB uses the original three prompts per speaker for F02–F10 and M02–M10 to
  diagnose the gap. The holdout uses three disjoint prompts from each of those same
  speakers, reserved until the settings were fixed. On 16 kHz laryngograph audio,
  sample cross-correlation at autocorrelation times, both at 60–600 Hz. Require
  agreement within 50 cents or two unvoiced readings. The high-F0 rows pool frames
  at or above 250 Hz corroborated by [closure-based EGG F0](egg_f0.py) from
  10 and 13 clips respectively.
- ARCTIC uses the committed EGG tracks. [SVD](SVD_EGG.md) uses the first 15 sessions
  per sex with both high and low-high-low /a/ in the session list.
- Sample vocadito corrected contours (excerpts 11–40) and imposed WORLD contours at
  each estimator's frame times. For [OPENGLOT I](https://doi.org/10.1016/j.specom.2019.01.005)
  synthetic vowels, compare pressure estimates with the measured glottal-flow fundamental
  at each output time. These controlled phonations cover six vowels and 14 pitch settings.

## Streaming timing and agreement

The [realtime contract](../../docs/design/realtime-feedback.md) specifies a 20 ms
packet cadence. A 50 ms window and ten hops of lookahead require 150 ms of input.
The eighth packet delivers the first complete result. Replay of the bundled sample
on an Apple M2 Max used 516 packets per rate. Timing includes packet accumulation,
queueing and measured PyO3 calls through frame return. It excludes device, transport,
UI and end-of-stream flush time.

| Rate | First output | Frame center to return p50 / p95 | Push p95 |
| --- | --- | --- | --- |
| 16 kHz | 160.142 ms | 130.135 / 135.147 ms | 0.151 ms |
| 48 kHz | 160.433 ms | 130.281 / 135.425 ms | 0.435 ms |

Both decoders share observations and transition costs. After flush their timestamps
and frame counts match. Streaming commits with 100 ms of future context, so later
audio can still change the offline path. Native and WASM streaming must agree bit for bit.
