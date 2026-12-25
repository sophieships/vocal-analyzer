# Probabilistic pitch comparison

Run `make bench-cache-link` in a fresh checkout. For missing inputs, run
`make bench-prob-pitch-cache` once, subject to the [OPENGLOT research terms](OPENGLOT.md).
`make bench-prob-pitch` scores cached audio without downloads and reports incomplete sets
as skipped. Set `VOCAL_ANALYZER_DATA_DIR` and `VOCAL_ANALYZER_CONFIG_DIR` to temporary
directories for these commands. Build with `make rust-develop` before scoring.
The harness runs serially.

## Pitch accuracy

Each cell gives **gross pitch error (%) / octave error (%) / fine MAE (Hz)**.
All methods use 16 kHz mono audio. The first three columns use 10 ms hops.
Praat uses two adaptive passes. Offline Viterbi and fixed-lag streaming use
60–700 Hz and a 0.50 voicing threshold. Equal counts identical offline and
streaming F0 values, including paired unvoiced decisions. Live room gating
is outside this comparison.

The Saved columns compare the two adapters. The original Praat adapter
(`Base` in the output) let the adaptive floor determine the second-pass hop.
The Rust adapter (`Saved`) calls the engine's two-pass tracker with 10 ms hops.
Both derive bounds from their own first pass.

| Set | Praat, 10 ms | Offline | Stream | Saved Praat | Saved Rust | Equal |
| --- | --- | --- | --- | --- | --- | --- |
| PTDB-TUG EGG (54) | 2.294 / 1.825 / 1.667 | 2.287 / 1.451 / 1.459 | 2.251 / 1.414 / 1.461 | 2.180 / 1.731 / 1.554 | 2.172 / 1.319 / 1.476 | 99.98% |
| High-F0 speech (191 frames) | 0.000 / 0.000 / 2.183 | 0.000 / 0.000 / 1.803 | 0.000 / 0.000 / 1.803 | 0.000 / 0.000 / 1.956 | 0.000 / 0.000 / 1.803 | 100.00% |
| PTDB-TUG holdout (54) | 1.745 / 1.046 / 1.614 | 1.929 / 1.146 / 1.390 | 2.115 / 1.332 / 1.392 | 1.851 / 1.221 / 1.576 | 1.817 / 1.176 / 1.396 | 99.95% |
| High-F0 holdout (150 frames) | 2.027 / 2.027 / 2.380 | 0.000 / 0.000 / 2.025 | 0.000 / 0.000 / 2.025 | 2.055 / 2.055 / 2.393 | 0.000 / 0.000 / 2.032 | 100.00% |
| ARCTIC EGG (30) | 0.127 / 0.022 / 1.337 | 0.079 / 0.079 / 1.405 | 0.079 / 0.079 / 1.405 | 0.098 / 0.022 / 1.410 | 0.079 / 0.079 / 1.400 | 100.00% |
| ARCTIC + white noise, 10 dB SNR (30) | 0.045 / 0.023 / 1.348 | 0.000 / 0.000 / 1.416 | 0.000 / 0.000 / 1.416 | 0.023 / 0.023 / 1.415 | 0.000 / 0.000 / 1.415 | 99.98% |
| ARCTIC + white noise, 5 dB SNR (30) | 0.000 / 0.000 / 1.397 | 0.000 / 0.000 / 1.458 | 0.000 / 0.000 / 1.458 | 0.000 / 0.000 / 1.420 | 0.000 / 0.000 / 1.462 | 99.98% |
| SVD EGG (60) | 0.942 / 0.942 / 0.715 | 0.133 / 0.133 / 0.914 | 0.335 / 0.335 / 0.914 | 0.947 / 0.947 / 0.727 | 0.000 / 0.000 / 0.914 | 99.82% |
| vocadito (30) | 2.014 / 1.807 / 0.781 | 1.256 / 1.139 / 0.479 | 1.156 / 1.097 / 0.482 | 2.019 / 1.803 / 0.766 | 1.150 / 1.035 / 0.512 | 99.68% |
| WORLD-resynth (56) | 0.200 / 0.009 / 1.399 | 0.022 / 0.000 / 1.143 | 0.022 / 0.000 / 1.143 | 0.055 / 0.005 / 1.370 | 0.022 / 0.000 / 1.142 | 99.99% |
| OPENGLOT I creaky (84) | 0.000 / 0.000 / 0.003 | 0.000 / 0.000 / 0.001 | 0.000 / 0.000 / 0.001 | 0.000 / 0.000 / 0.003 | 0.000 / 0.000 / 0.001 | 100.00% |
| OPENGLOT I breathy (84) | 0.000 / 0.000 / 0.008 | 0.000 / 0.000 / 0.001 | 0.000 / 0.000 / 0.001 | 0.000 / 0.000 / 0.008 | 0.000 / 0.000 / 0.001 | 100.00% |

Both fixed-bound decoders and the saved Rust adapter meet the 2.29% PTDB-TUG
gross pitch error (GPE) target and have zero gross errors on both high-F0
subsets. We selected filter settings on the original prompts and ARCTIC.
The disjoint prompts use the same speakers. On those prompts, the 10 ms Praat
comparison has lower GPE than either fixed-bound decoder.

## Voicing

Each cell gives **missed voicing (%) / false voicing (%) / voicing agreement (%)**.
The denominators are reference-voiced frames, reference-unvoiced frames and all
scored frames, respectively. A dash means there are no unvoiced reference frames.
The [scorer](pitch_frame_metrics.py) counts an absent class as zero error
when averaging across clips.

| Set | Praat, 10 ms | Offline | Stream | Saved Praat | Saved Rust |
| --- | --- | --- | --- | --- | --- |
| PTDB-TUG EGG (54) | 16.58 / 3.52 / 91.35 | 17.91 / 4.20 / 90.67 | 17.89 / 4.19 / 90.69 | 16.58 / 3.42 / 91.36 | 18.55 / 4.01 / 90.63 |
| High-F0 speech (191 frames) | 0.00 / — / 100.00 | 0.00 / — / 100.00 | 0.00 / — / 100.00 | 0.00 / — / 100.00 | 0.00 / — / 100.00 |
| PTDB-TUG holdout (54) | 18.23 / 2.92 / 91.01 | 19.96 / 3.32 / 90.36 | 19.95 / 3.33 / 90.36 | 18.26 / 2.84 / 91.08 | 20.33 / 3.16 / 90.33 |
| High-F0 holdout (150 frames) | 1.33 / — / 98.67 | 0.00 / — / 100.00 | 0.00 / — / 100.00 | 2.67 / — / 97.33 | 0.00 / — / 100.00 |
| ARCTIC EGG (30) | 2.04 / 2.93 / 97.54 | 3.94 / 6.47 / 94.91 | 3.94 / 6.47 / 94.91 | 1.97 / 3.00 / 97.57 | 4.16 / 5.53 / 95.11 |
| ARCTIC + white noise, 10 dB SNR (30) | 4.72 / 1.51 / 96.40 | 6.41 / 1.54 / 95.41 | 6.39 / 1.54 / 95.42 | 4.58 / 1.39 / 96.55 | 6.39 / 1.54 / 95.42 |
| ARCTIC + white noise, 5 dB SNR (30) | 11.43 / 0.57 / 92.54 | 10.75 / 0.77 / 92.95 | 10.77 / 0.77 / 92.94 | 11.53 / 0.53 / 92.50 | 10.61 / 0.77 / 93.04 |
| SVD EGG (60) | 0.01 / 1.67 / 99.96 | 0.17 / 1.67 / 99.80 | 0.17 / 1.67 / 99.80 | 0.04 / 1.67 / 99.93 | 0.16 / 1.67 / 99.81 |
| vocadito (30) | 4.48 / 15.55 / 91.70 | 0.41 / 28.75 / 90.17 | 0.41 / 28.75 / 90.17 | 4.48 / 15.32 / 91.78 | 0.83 / 26.94 / 90.43 |
| WORLD-resynth (56) | 16.83 / 2.67 / 85.64 | 10.23 / 2.31 / 91.38 | 10.23 / 2.36 / 91.37 | 17.08 / 1.87 / 85.72 | 10.29 / 2.19 / 91.37 |
| OPENGLOT I creaky (84) | 0.00 / — / 100.00 | 0.00 / — / 100.00 | 0.00 / — / 100.00 | 0.00 / — / 100.00 | 0.00 / — / 100.00 |
| OPENGLOT I breathy (84) | 0.00 / — / 100.00 | 0.00 / — / 100.00 | 0.00 / — / 100.00 | 0.00 / — / 100.00 | 0.00 / — / 100.00 |

## Noise and frication

Full-band autocorrelation divides periodic energy by power that includes
frication and broadband noise. This can push a voiced frame below the 0.50
threshold. Applying a 2.7 kHz second-order Butterworth low-pass to every
input reduced saved ARCTIC misses at 5 dB to 9.61%, but raised offline
PTDB-TUG GPE to 2.366% and clean saved ARCTIC false voicing to 6.68%.

The tracker now weights the autocorrelation power spectrum by
`1 / (1 + (f / 2500 Hz)^4)` only for frames with substantial, diffuse
high-frequency energy. The 4–7.5 kHz band's squared mean magnitude must
exceed 70% of its mean power and, multiplied by its bin count, 8% of
total spectral power. Over 4% of the power must lie below 350 Hz
to avoid amplifying isolated high tones in noise. Harmonic salience still
uses the full spectrum.

On the live 44.1 kHz voiced frication fixture (voice amplitude 0.2, noise
amplitude 0.5), all 20 packet centers from 400 to 800 ms were voiced and
there were zero sibilant segments. The breathy 178 Hz fixture stayed voiced
for all seven centers from 220 to 360 ms. Both tests supply trailing silence
to release the delayed frames. The weak 430 Hz off-context tail remains
unvoiced at the end.

On saved ARCTIC, missed voicing fell from 23.45% to 10.61% at 5 dB and
from 9.99% to 6.39% at 10 dB compared with the high-pass alone.
False voicing rose from 0.21% and 0.77% to 0.77% and 1.54%, respectively.
On vocadito the Rust methods still miss fewer voiced frames and produce
more false positives than Praat.

## Low-frequency rumble

Strong sub-50 Hz rumble delays the first autocorrelation zero crossing
past a genuine period. Removing the crossing test admits false ceiling
estimates on pure drift. Both decoders apply a causal fourth-order 55 Hz
Butterworth high-pass once before framing. The two sections share state
across windows and chunks.

Removing rumble also exposes quiet 50–75 Hz residue close to the 60 Hz
floor. On clean ARCTIC the extra false positives had a median near
64.7 Hz and −51.5 dBFS. The high-pass alone raised fixed-bound offline
false voicing from 4.94% to 6.81%. The tracker now rejects frames below
0.005 RMS when over half the spectral power is in bins below about 80 Hz.
This can also exclude very quiet low tones. Clean ARCTIC false voicing
was then 6.47% offline and 5.53% saved, down from 5.55% saved
with the high-pass alone. Both rates remained above Praat.

The offline and saved trackers now scale that gate and the 0.0001 RMS silence
gate with the loudest 50 ms frame of the recording, so input gain does not
change which frames are voiced. Scaling changes nothing for a recording whose
loudest frame is 0.158 RMS (−16 dBFS). A recording that never
rises above 0.0001 RMS keeps the fixed gates and stays unvoiced. The live
smoother cannot know the loudest frame in advance and keeps the fixed gates,
so its decisions still depend on input gain and can differ from the offline
ones in quiet passages.

Following the loudest frame has two known costs. A loud event that fills a
frame, such as a door slam, raises both gates and can leave a much quieter low
voice in the same recording unvoiced. A quiet take with mains hum is now read
like the same take at normal level, so hum near the pitch floor can count as
voice in its pauses.

All offline and saved results on this page were measured with fixed gates.
They have not been measured again since the gates began to follow the
loudest frame.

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
- All three ARCTIC conditions use the same committed EGG tracks. Each noisy condition
  adds white Gaussian noise to the 16 kHz microphone signal at 5 or 10 dB SNR relative
  to each whole clip's mean power. One NumPy `default_rng(42)` supplies the noise
  in anchor order, restarting for each condition.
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
| Smoother | 16 kHz | 160.150 ms | 135.150 ms | 0.152 ms |
| Analyzer | 16 kHz | 160.190 ms | 125.221 ms | 0.221 ms |
| Smoother | 48 kHz | 160.411 ms | 135.421 ms | 0.427 ms |
| Analyzer | 48 kHz | 160.466 ms | 125.612 ms | 0.612 ms |

Both decoders share observations and transition costs. After flush their timestamps
and frame counts match. Streaming commits with 100 ms of future context, so later
audio can still change the offline path. Native and WASM streaming must agree bit for bit.
