# KEELE and FDA pitch validation

Issue #1368. The study scored 10 KEELE passages and 100 FDA utterances. Across
the three high KEELE passages, the analyzer made 0 octave errors in 1,312
mutually voiced frames in the supplied 250–300 Hz band and returned no estimate
on 51 other frames in the band.

## Measurement provenance

Use the research-local caches documented in [Corpus Sourcing](CORPUS_SOURCING.md).

```sh
make bench-keele-fda KEELE_FDA_ARGS="--output benchmarks/.artifacts/keele-fda.json"
```

The aggregates came from one cache-only run on November 20, 2026, with
Parselmouth 0.4.7 and the shipped pitch estimator at analyzer
revision `2b7e9548`. The adapter verified both archive SHA-256 hashes before
reading. This report contains aggregate measurements. Corpus audio and source
label tables stay in the local cache.

| Archive | Size (bytes) | SHA-256 |
| --- | ---: | --- |
| KEELE.zip | 22,782,212 | `0c0292cf7838cf837bc6515fdbcdced0f725a47d7281e0280afdd87dab9e88c8` |
| fda_eval.tar.gz | 17,097,034 | `7f619d673c6ac09e698da9c57df76ad28f48638697fbfaf81db9759c6bd8b512` |

Both corpora provide speech and laryngograph signals at 20 kHz. The shipped
adaptive estimator reads speech downsampled to 16 kHz. The study pairs each
10 ms reference center with its nearest analyzer frame within half a hop of
the track. Among eligible frames, distances equal within 1 ns favor the
earlier frame. FDA F0 is interpolated within each uninterrupted pulse-spacing
segment. Gaps and times outside the segments read as unvoiced.

FDA speech and laryngograph amplitudes use signed 16-bit storage-word full
scale. The archive README describes 12-bit laryngograph sampling. A scan of
6,632,000 samples across all 100 laryngograph files found 91,617 samples in 51
files outside the signed 12-bit range. Stored values ranged from -5,075 to
+7,651 sample counts. FDA pitch scores use the speech and supplied F0 events.

Missing rates divide by reference-voiced frames, false voiced rates divide by
reference-unvoiced frames, and voiced precision and recall use the positive
reference class. Gross pitch errors exceed 20% relative error. Octave errors
have estimate-to-reference ratios of 0.45–0.55 or 1.8–2.2. Both rates divide
by mutually voiced frames. Fine pitch statistics use mutually voiced frames
within 20% relative error. Bias is estimate minus reference.

## High-F0 KEELE passages

The 250–300 Hz band includes 250 Hz and excludes 300 Hz. Positive labels over the whole native passage determine the mean F0.

Benchmark command above. One cache-only benchmark run.

| Passage | Mean F0 (Hz) | Whole-passage octave errors (% and frames) | Supplied band (frames) | Supplied-band octave errors (% and frames) | Band with no estimate (frames) |
| --- | ---: | ---: | ---: | ---: | ---: |
| f2nw0000 | 226.41 | 1.17% (21/1,790) | 470 | 0.00% (0/452) | 18 |
| f4nw0000 | 230.66 | 1.02% (16/1,564) | 461 | 0.00% (0/435) | 26 |
| f5nw0000 | 228.56 | 0.22% (4/1,782) | 432 | 0.00% (0/425) | 7 |

## Raw EGG adjudication

Every 10 ms frame in either 250–300 Hz selection was screened. The raw 20 kHz EGG was band-passed at 20–1,500 Hz. The benchmark compared the median cycle spacing from derivative peaks within a 32 ms window with Praat autocorrelation sampled at the same center. A raw EGG F0 requires both positive readings within 50 cents. Supplied high F0 gets EGG support when the agreed reading is within 20% of the supplied F0. The separate raw EGG band uses the agreed EGG frequency for band selection and scoring.

Benchmark command above. One cache-only benchmark run.

| Passage | Supplied high intervals (count) | Supplied high with EGG support (frames) | EGG ambiguous (frames) | Both readers unvoiced (frames) | Raw EGG high intervals (count) | Raw EGG high (frames) | Reference half / double candidates (frames) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| f2nw0000 | 63 | 420 | 50 | 0 | 53 | 402 | 0 / 0 |
| f4nw0000 | 71 | 415 | 40 | 6 | 58 | 391 | 1 / 0 |
| f5nw0000 | 66 | 426 | 6 | 0 | 60 | 424 | 0 / 0 |

Benchmark command above. One cache-only benchmark run.

| Passage | EGG-supported supplied-band octave errors (% and frames) | Supported band with no estimate (frames) | Raw EGG-band octave errors (% and frames) | Raw EGG band with no estimate (frames) |
| --- | ---: | ---: | ---: | ---: |
| f2nw0000 | 0.00% (0/415) | 5 | 0.00% (0/390) | 12 |
| f4nw0000 | 0.00% (0/402) | 13 | 0.00% (0/370) | 21 |
| f5nw0000 | 0.00% (0/421) | 5 | 0.00% (0/405) | 19 |

The raw EGG band also included 31 frames with supplied unvoiced labels and 10 with supplied uncertainty labels. The positive-label disagreements over 20% were confined to the halving candidate shown above. The 96 ambiguous frames and six frames where both EGG readers were unvoiced were kept out of the EGG-supported scores.

## KEELE uncertainty and voiced/unvoiced scores

KEELE's original −1 flag means periodic speech without an EGG reference. Its mirror converted the flag to −20,000 by taking the reciprocal of −1 sample at 20 kHz. The adapter restores −1. Other negative values carry an EGG F0 where speech periodicity is unclear. Both states are masked in the primary comparison. [Original paper](https://doi.org/10.21437/Eurospeech.1995-191).

Benchmark command above. One cache-only benchmark run.

| Group | Mask policy | Scored frames (count) | V/UV agreement (%) | Voiced precision (%) | Voiced recall (%) | False voiced (%) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| KEELE all | Masked | 32,491 | 93.91 | 98.64 | 89.56 | 1.35 |
| KEELE all | Uncertain as unvoiced | 33,659 | 93.46 | 97.24 | 89.56 | 2.58 |
| KEELE female | Masked | 16,229 | 95.27 | 99.31 | 91.71 | 0.72 |
| KEELE female | Uncertain as unvoiced | 16,654 | 94.91 | 98.32 | 91.71 | 1.68 |
| KEELE male | Masked | 16,262 | 92.55 | 97.93 | 87.35 | 1.95 |
| KEELE male | Uncertain as unvoiced | 17,005 | 92.04 | 96.10 | 87.35 | 3.42 |
| f2nw0000 | Masked | 3,256 | 96.16 | 99.28 | 94.11 | 0.96 |
| f2nw0000 | Uncertain as unvoiced | 3,367 | 95.90 | 98.57 | 94.11 | 1.77 |
| f4nw0000 | Masked | 3,075 | 91.97 | 99.49 | 86.74 | 0.63 |
| f4nw0000 | Uncertain as unvoiced | 3,157 | 91.64 | 98.43 | 86.74 | 1.85 |
| f5nw0000 | Masked | 3,802 | 97.66 | 99.28 | 95.91 | 0.67 |
| f5nw0000 | Uncertain as unvoiced | 3,867 | 97.05 | 97.91 | 95.91 | 1.89 |

Benchmark command above. One cache-only benchmark run.

| Group | Uncertain state | Uncertain frames (count) | Analyzer-voiced frames (count) |
| --- | ---: | ---: | ---: |
| KEELE all | Periodic EGG only | 659 | 57 |
| KEELE all | Periodic speech only | 509 | 165 |
| KEELE female | Periodic EGG only | 232 | 10 |
| KEELE female | Periodic speech only | 193 | 70 |
| KEELE male | Periodic EGG only | 427 | 47 |
| KEELE male | Periodic speech only | 316 | 95 |
| f2nw0000 | Periodic EGG only | 97 | 4 |
| f2nw0000 | Periodic speech only | 14 | 9 |
| f4nw0000 | Periodic EGG only | 32 | 1 |
| f4nw0000 | Periodic speech only | 50 | 16 |
| f5nw0000 | Periodic EGG only | 16 | 1 |
| f5nw0000 | Periodic speech only | 49 | 24 |

## FDA versus KEELE with the same metrics

The tables pool frames over the available speakers. KEELE numbers use the primary uncertainty mask. FDA has no published uncertainty state in its .fx tracks.

Benchmark command above. One cache-only benchmark run.

| Corpus group | Recordings / speakers (counts) | Scored (frames) | Reference voiced (frames) | Analyzer voiced (frames) | Mutual voiced (frames) | V/UV agreement (%) | Voiced precision (%) | Voiced recall (%) | Missing (%) | False voiced (%) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| KEELE all | 10 / 10 | 32,491 | 16,960 | 15,399 | 15,190 | 93.91 | 98.64 | 89.56 | 10.44 | 1.35 |
| KEELE female | 5 / 5 | 16,229 | 8,604 | 7,946 | 7,891 | 95.27 | 99.31 | 91.71 | 8.29 | 0.72 |
| KEELE male | 5 / 5 | 16,262 | 8,356 | 7,453 | 7,299 | 92.55 | 97.93 | 87.35 | 12.65 | 1.95 |
| FDA all | 100 / 2 | 32,686 | 12,340 | 12,065 | 11,486 | 95.62 | 95.20 | 93.08 | 6.92 | 2.85 |
| FDA female | 50 / 1 | 18,354 | 6,549 | 6,429 | 6,169 | 96.51 | 95.96 | 94.20 | 5.80 | 2.20 |
| FDA male | 50 / 1 | 14,332 | 5,791 | 5,636 | 5,317 | 94.47 | 94.34 | 91.81 | 8.19 | 3.73 |

Benchmark command above. One cache-only benchmark run.

| Corpus group | Gross pitch error (%) | Octave errors (% and frames) | Fine bias (Hz) | Fine absolute bias (Hz) | Fine MAE (Hz) | Fine RMSE (Hz) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| KEELE all | 0.90 | 0.61% (93/15,190) | +0.17 | 0.17 | 2.19 | 4.11 |
| KEELE female | 1.09 | 0.71% (56/7,891) | +0.42 | 0.42 | 2.57 | 4.99 |
| KEELE male | 0.70 | 0.51% (37/7,299) | -0.09 | 0.09 | 1.79 | 2.88 |
| FDA all | 0.53 | 0.06% (7/11,486) | +0.57 | 0.57 | 2.70 | 4.79 |
| FDA female | 0.62 | 0.11% (7/6,169) | +0.48 | 0.48 | 3.55 | 5.95 |
| FDA male | 0.43 | 0.00% (0/5,317) | +0.67 | 0.67 | 1.73 | 2.92 |


## Limits

The raw EGG audit supports a likely supplied-reference halving episode near
21.02 s in `f4nw0000`. The audit leaves the supplied labels intact. This study
sets no strict error threshold.

FDA's female reference has a 120 Hz lower limit and offers no female vocal
fry coverage. FDA's pulse-spacing labels and KEELE's autocorrelation labels
come from different speakers and speech material, so the comparison cannot
isolate the effect of reference method. Both corpora are research-local.

- [KEELE reference method](https://doi.org/10.21437/Eurospeech.1995-191)
- [FDA reference method](https://doi.org/10.21437/Eurospeech.1993-241)
