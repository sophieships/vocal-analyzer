# Which pitch errors come from voicing?

Keep the current bounds. On clean PTDB-TUG, the fixed-lag tracker missed
166 of 1,219 low-pitch frames at Practice bounds and 131 at wider bounds.
Across the full clean set, widening the range increased false detections
from 1,151 to 1,165 and octave errors from 99 to 107. Changing both bounds
together cannot isolate the effect of the pitch floor.

Filtered Praat made fewer combined errors on clean and noisy speech in both
corpora. It also produced 272 more false detections than the Practice tracker
on noisy PTDB-TUG. The ordering changed with the competing voice. On PTDB-TUG,
Praat did better against F01 and worse against M01. Two interfering clips
cannot establish a general advantage with background speech.

## Paired speaker results

Combined error counts a missed voiced frame, a false detection or a gross
pitch error once. Pool frames within each target speaker and average the
speaker percentages equally. Positive differences mean more errors than
filtered Praat. Differences use unrounded scores and give percentage points
with 95% paired speaker bootstrap intervals. Resample the speaker differences
2,000 times with seed 1366 and take the 2.5th and 97.5th percentiles.
These development intervals describe the sampled people and fixed inputs.
ARCTIC has only three speakers. Treat its comparisons as descriptive.

Practice and Wide are fixed-lag trackers at 75–600 and 60–700 Hz respectively.
Saved is the adaptive Rust tracker. Noise and both competing voices (F01 and
M01) are 5 dB below the target. The −20 dB rows reduce the target gain alone.

| Condition | Praat % | Saved % | Practice % | Wide % | Saved minus Praat | Practice minus Praat |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| PTDB Clean | 9.06 | 9.98 | 9.99 | 9.94 | +0.92 [+0.60, +1.27] | +0.94 [+0.53, +1.34] |
| PTDB Noise | 9.11 | 10.30 | 10.26 | 10.19 | +1.18 [+0.50, +2.05] | +1.15 [+0.44, +1.98] |
| PTDB −20 dB | 9.06 | 9.85 | 9.84 | 9.80 | +0.79 [+0.50, +1.10] | +0.78 [+0.41, +1.14] |
| PTDB F01 | 17.31 | 18.29 | 18.42 | 18.52 | +0.98 [+0.22, +1.88] | +1.12 [+0.46, +1.83] |
| PTDB M01 | 17.47 | 15.90 | 16.18 | 16.31 | -1.57 [-2.73, -0.51] | -1.29 [-2.31, -0.37] |
| ARCTIC Clean | 2.22 | 5.00 | 4.98 | 5.06 | +2.78 [+2.66, +2.93] | +2.76 [+2.55, +3.08] |
| ARCTIC Noise | 2.98 | 6.96 | 7.01 | 7.07 | +3.98 [+2.17, +7.27] | +4.04 [+2.17, +7.44] |
| ARCTIC −20 dB | 2.22 | 5.00 | 4.89 | 4.92 | +2.78 [+2.66, +2.93] | +2.67 [+2.55, +2.81] |
| ARCTIC F01 | 9.90 | 9.15 | 9.58 | 9.49 | -0.75 [-4.01, +1.48] | -0.32 [-3.76, +1.86] |
| ARCTIC M01 | 11.43 | 9.81 | 10.44 | 10.41 | -1.62 [-3.80, +0.87] | -1.00 [-3.55, +0.79] |

## Frame counts

The first three columns give **misses / false detections / gross errors /
octave errors**. Octave errors are a subset of gross errors. The last two
columns give **voicing disagreements / pitch disagreements** with filtered
Praat. A pitch disagreement exceeds 20% of Praat’s reading when both give
a frequency. The independent EGG labels determine the error counts.

| Condition | Praat | Saved | Practice | Saved disagreements | Practice disagreements |
| --- | ---: | ---: | ---: | ---: | ---: |
| PTDB Clean | 1,681 / 1,018 / 139 / 117 | 1,898 / 1,117 / 150 / 95 | 1,871 / 1,151 / 153 / 99 | 974 / 66 | 963 / 64 |
| PTDB Noise | 1,750 / 942 / 157 / 141 | 2,474 / 671 / 134 / 122 | 2,458 / 670 / 141 / 129 | 1,051 / 99 | 1,036 / 100 |
| PTDB −20 dB | 1,681 / 1,018 / 139 / 117 | 1,916 / 1,067 / 135 / 92 | 1,886 / 1,093 / 140 / 97 | 912 / 66 | 894 / 64 |
| PTDB F01 | 1,828 / 3,037 / 831 / 364 | 2,077 / 3,253 / 666 / 142 | 1,894 / 3,322 / 841 / 299 | 1,747 / 442 | 1,535 / 367 |
| PTDB M01 | 2,364 / 2,388 / 924 / 373 | 2,578 / 2,191 / 428 / 153 | 2,435 / 2,313 / 541 / 188 | 1,905 / 469 | 1,656 / 428 |
| ARCTIC Clean | 110 / 54 / 1 / 1 | 202 / 171 / 2 / 2 | 196 / 176 / 2 / 2 | 315 / 0 | 312 / 0 |
| ARCTIC Noise | 167 / 52 / 1 / 1 | 490 / 24 / 0 / 0 | 494 / 24 / 0 / 0 | 369 / 0 | 373 / 0 |
| ARCTIC −20 dB | 110 / 54 / 1 / 1 | 202 / 171 / 2 / 2 | 196 / 169 / 2 / 2 | 315 / 0 | 305 / 0 |
| ARCTIC F01 | 498 / 178 / 54 / 30 | 424 / 220 / 36 / 13 | 434 / 233 / 46 / 20 | 478 / 104 | 469 / 40 |
| ARCTIC M01 | 502 / 263 / 89 / 38 | 409 / 266 / 59 / 40 | 403 / 316 / 64 / 38 | 544 / 58 | 486 / 63 |

PTDB-TUG contributes 9,249 voiced and 24,846 unvoiced frames per condition.
ARCTIC contributes 4,609 voiced and 2,931 unvoiced frames. Exclude 5,332 and
1,020 ambiguous frames respectively. The [scorer](voicing_scores.py) reports
misses per voiced frame, false detections per unvoiced frame, and gross
and octave errors per mutually voiced frame. Gross error exceeds 20% of
the reference. Octave ratios are 0.45–0.55 or 1.8–2.2 inclusive. Each
paired rate uses only speakers with a denominator for both methods. The
JSON includes those counts, all four sets of frame counts and intervals
for each endpoint.

## Low and high pitch and the first frame after a pause

Each cell gives combined error counts for **Praat / Saved / Practice / Wide**.
PTDB-TUG has 1,219 low frames (60–100 Hz, 15 people) and 191 high frames
(250 Hz or above, five people). Select these times by agreement with a
closure-based EGG estimate and score against the original reference.
ARCTIC lacks this extra selection. An attack is the first voiced frame
immediately after at least ten consecutive unvoiced labels. An ambiguous
label breaks the run. This gives 58 PTDB-TUG and 25 ARCTIC attacks. An
unvoiced interval can contain sound. These samples do not measure how
long the detector takes to settle.

| Condition | Low | High | Attack |
| --- | ---: | ---: | ---: |
| PTDB Clean | 90 / 187 / 178 / 143 | 0 / 0 / 0 / 0 | 36 / 37 / 38 / 37 |
| PTDB Noise | 117 / 302 / 301 / 260 | 0 / 0 / 0 / 0 | 37 / 43 / 41 / 43 |
| PTDB −20 dB | 90 / 188 / 178 / 143 | 0 / 0 / 0 / 0 | 36 / 38 / 38 / 37 |
| PTDB F01 | 211 / 343 / 287 / 264 | 17 / 5 / 5 / 5 | 37 / 41 / 43 / 42 |
| PTDB M01 | 275 / 330 / 335 / 308 | 37 / 11 / 11 / 11 | 41 / 45 / 45 / 44 |
| ARCTIC Clean | — | — | 6 / 19 / 19 / 19 |
| ARCTIC Noise | — | — | 7 / 22 / 22 / 22 |
| ARCTIC −20 dB | — | — | 6 / 19 / 19 / 19 |
| ARCTIC F01 | — | — | 10 / 22 / 22 / 22 |
| ARCTIC M01 | — | — | 9 / 21 / 21 / 21 |

## Cost and repeatability

Two complete runs gave identical inputs and scores. The table shows the
second run on an Apple M2 Max. CPU columns give milliseconds per second
of audio. Praat includes process startup, WAV reads and script output for
each condition. Rust includes Python binding calls on decoded audio.
The fixed-lag timing model carries a slow packet’s backlog forward.
Delay runs from frame center to modeled return, including lookahead and
the measured push time. It excludes capture, transport and rendering.
The final flush contributes to accuracy and CPU only.

The final column gives the SHA-256 prefix for each condition. Hash the
numbered WAV bytes followed by that clip’s reference time and frequency
pairs as little-endian float64 in selection order.

| Condition | Praat | Saved | Practice | Wide | Practice p95 delay (ms) | SHA-256 prefix |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| PTDB Clean | 4.19 | 13.19 | 5.96 | 6.40 | 135.136 | a249732b9d28 |
| PTDB Noise | 4.30 | 13.28 | 6.37 | 6.71 | 135.135 | 8e709704a889 |
| PTDB −20 dB | 4.01 | 7.54 | 3.08 | 3.30 | 135.129 | 352792fd451f |
| PTDB F01 | 4.24 | 13.72 | 6.04 | 6.42 | 135.133 | be26056cde45 |
| PTDB M01 | 4.27 | 13.51 | 6.15 | 6.60 | 135.134 | 04f31fea9d52 |
| ARCTIC Clean | 5.71 | 15.93 | 6.03 | 6.41 | 135.131 | 0ac345ec6248 |
| ARCTIC Noise | 5.51 | 15.87 | 6.39 | 6.79 | 135.138 | 0bbaa2124556 |
| ARCTIC −20 dB | 5.45 | 15.56 | 5.83 | 6.18 | 135.133 | ea1b80a71d5c |
| ARCTIC F01 | 5.35 | 15.70 | 6.10 | 6.50 | 135.128 | c6a6c6f3dec4 |
| ARCTIC M01 | 5.31 | 15.87 | 6.09 | 6.46 | 135.13 | 1524c062ff10 |

## How to reproduce

Use `make sync`, `make web-install`, `make rust-develop` and
`make bench-cache-link` with temporary application data and configuration
directories. Use the executable from the
[Praat 7.0.03 release](https://github.com/praat/praat.github.io/releases/tag/v7.0.03).
The CPU measurement uses POSIX process accounting. Cache downloads and
per-recording data stay outside Git.

```sh
make bench-pitch-voicing-cache
make -s bench-pitch-voicing PRAAT="$praat" > "$work/voicing.json"
```

The [runner](pitch_voicing.py) requires all 54 original PTDB-TUG clips
from 18 speakers and all 30 CMU ARCTIC anchors from three speakers. Follow
the [corpus notices](CORPUS_SOURCING.md) for PTDB-TUG (Pirker, Wohlmayr,
Petrik and Pernkopf, 2011, ODbL 1.0 and DbCL 1.0) and CMU ARCTIC.
These are [previously exposed selections](COHORTS.md). The two competing
speakers supply interference only. The study uses no reserved recordings.

Every tracker reads the same mono 16 kHz 32-bit PCM WAV. The quiet version
reduces amplitude by a factor of ten. This tests gain. It cannot represent
the changes in phonation when people speak softly. Noise uses Gaussian
samples from NumPy’s default generator with seed 42 restarted for each
corpus. Each competing voice starts at sample zero and repeats or ends
early to match the target length. Scale each interference signal to 5 dB
below the target using whole-clip mean power. If a mixture reaches full
scale, scale the whole mixture to 0.99 peak.

The [Praat script](filtered.praat) uses filtered autocorrelation with a
10 ms hop and the 50–800 Hz defaults. Saved Rust uses the engine’s two
adaptive passes. The two fixed-lag runs share ten hops of lookahead and
20 ms input packets. Practice uses 75–600 Hz, the default range of the
live analyzer. Wide uses the older benchmark’s 60–700 Hz. Both measure
the pitch tracker before room-level and onset checks. A tracker output
does not establish that a hint appeared in Practice.

Use the original [EGG reference grids](PROB_PITCH.md#scoring-and-samples)
for every condition. At each labeled time, take the nearest estimate
within half a hop. Count uncovered edges as unvoiced. Keep the target
labels during overlap, so detecting only the competing voice during a
target pause counts against the tracker. Matching the frequency alone
cannot identify which person the tracker followed.
