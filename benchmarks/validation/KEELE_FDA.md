# KEELE and FDA pitch validation

The study scored 10 KEELE passages and 100 FDA utterances. Across
the three high KEELE passages, the analyzer made 0 octave errors in 1,312
mutually voiced frames in the supplied 250–300 Hz band and returned no estimate
on 51 other frames in the band.

## Running the study

Place both original archives in `benchmarks/.cache/downloads/research-local/`.
The adapter checks the archive sizes and pinned SHA-256 hashes before reading
the speech, KEELE EGG and reference members. The downloads total 39,879,246 bytes.
The study runs outside the default suites and baseline registry.

```sh
cache=benchmarks/.cache/downloads/research-local
mkdir -p "$cache"
curl -fL --max-filesize 22782212 'https://zenodo.org/records/3921794/files/KEELE.zip?download=1' -o "$cache/KEELE.zip"
curl -fL --max-filesize 17097034 'https://www.cstr.ed.ac.uk/research/projects/fda/fda_eval.tar.gz' -o "$cache/fda_eval.tar.gz"
make bench-keele-fda
```

Use `KEELE_FDA_ARGS="--output path/to/results.json"` to save the aggregate
JSON. The command uses the shipped adaptive pitch estimator and PTDB-TUG
frame metrics with a 10 ms hop. KEELE is scored at its label times. FDA F0 is
interpolated at the analyzer's frame times between events within each
uninterrupted contour. Gaps are scored as unvoiced. Its original
reference floor is 50 Hz for the male speaker and 120 Hz for the female
speaker, so the latter offers no female vocal fry coverage.

KEELE's primary scores exclude both negative-F0 uncertainty states. The adapter
restores the original speech-only flag of −1 from the mirror's −20,000 value.
The JSON reports the states separately and shows the effect of counting them
as unvoiced. It reports the three high-F0 passages separately and checks the
supplied 250–300 Hz annotations against raw EGG cycle spacing and
autocorrelation. The report covers both directions of octave disagreement.
Corpus materials stay in the research-local cache, and no thresholds are
set from this study.

## Measurement provenance

The aggregates came from two cache-only runs on November 20, 2026, with
Parselmouth 0.4.7 and the shipped pitch estimator at analyzer
revision `a797b7b5`. The KEELE results are from the first run. The FDA rows
are from a rerun after FDA scoring moved to the analyzer's frame times; the
pitch estimator did not change between the runs. The adapter verified both
archive SHA-256 hashes before reading. This report contains aggregate
measurements. Corpus audio and source label tables stay in the local cache.

**Run** — `make bench-keele-fda` (KEELE and FDA archive checks) on 2026-11-20 at `a797b7b5` (analyzer revision).

| Archive | Size (bytes) | SHA-256 |
| --- | ---: | --- |
| KEELE.zip | 22,782,212 | `0c0292cf7838cf837bc6515fdbcdced0f725a47d7281e0280afdd87dab9e88c8` |
| fda_eval.tar.gz | 17,097,034 | `7f619d673c6ac09e698da9c57df76ad28f48638697fbfaf81db9759c6bd8b512` |

Both corpora provide speech and laryngograph signals at 20 kHz. The shipped
adaptive estimator reads speech downsampled to 16 kHz and returns one frame
every 10 ms. KEELE is scored at its 10 ms reference centers: each center takes
its nearest analyzer frame within half a hop of the track. FDA is scored at the
analyzer's own frame times: its F0 is interpolated between events within each
uninterrupted pulse-spacing segment, and gaps and times outside the segments
read as unvoiced. FDA scores use the speech, read at signed 16-bit full scale,
and the supplied F0 events; the benchmark does not read the FDA laryngograph
files.

Missing rates divide by reference-voiced frames, false voiced rates divide by
reference-unvoiced frames, and voiced precision and recall use the positive
reference class. Gross pitch errors exceed 20% relative error. Octave errors
have estimate-to-reference ratios of 0.45–0.55 or 1.8–2.2. Both rates divide
by mutually voiced frames. Fine pitch statistics use mutually voiced frames
within 20% relative error. Bias is estimate minus reference.

## High-F0 KEELE passages

The 250–300 Hz band includes 250 Hz and excludes 300 Hz. Positive labels over the whole native passage determine the mean F0.

Benchmark command above. One cache-only benchmark run.

**Run** — `make bench-keele-fda` (KEELE first scoring pass) on 2026-11-20 at `a797b7b5` (analyzer revision).

| Passage | Mean F0 (Hz) | Whole-passage octave errors (% and frames) | Supplied band (frames) | Supplied-band octave errors (% and frames) | Band with no estimate (frames) |
| --- | ---: | ---: | ---: | ---: | ---: |
| f2nw0000 | 226.41 | 1.17% (21/1,790) | 470 | 0.00% (0/452) | 18 |
| f4nw0000 | 230.66 | 1.02% (16/1,564) | 461 | 0.00% (0/435) | 26 |
| f5nw0000 | 228.56 | 0.22% (4/1,782) | 432 | 0.00% (0/425) | 7 |

## Raw EGG adjudication

Every 10 ms frame in either 250–300 Hz selection was screened. The raw 20 kHz EGG was band-passed at 20–1,500 Hz. The benchmark compared the median cycle F0 (the median of the reciprocal cycle periods) from derivative peaks within a 32 ms window with Praat autocorrelation sampled at the same center. A raw EGG F0 requires both positive readings within 50 cents. Supplied high F0 gets EGG support when the agreed reading is within 20% of the supplied F0. The separate raw EGG band uses the agreed EGG frequency for band selection and scoring.

Benchmark command above. One cache-only benchmark run.

**Run** — `make bench-keele-fda` (KEELE first scoring pass) on 2026-11-20 at `a797b7b5` (analyzer revision).

| Passage | Supplied high intervals (count) | Supplied high with EGG support (frames) | EGG ambiguous (frames) | Both readers unvoiced (frames) | Raw EGG high intervals (count) | Raw EGG high (frames) | Reference half / double candidates (frames) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| f2nw0000 | 63 | 420 | 50 | 0 | 53 | 402 | 0 / 0 |
| f4nw0000 | 71 | 415 | 40 | 6 | 58 | 391 | 1 / 0 |
| f5nw0000 | 66 | 426 | 6 | 0 | 60 | 424 | 0 / 0 |

Benchmark command above. One cache-only benchmark run.

**Run** — `make bench-keele-fda` (KEELE first scoring pass) on 2026-11-20 at `a797b7b5` (analyzer revision).

| Passage | EGG-supported supplied-band octave errors (% and frames) | Supported band with no estimate (frames) | Raw EGG-band octave errors (% and frames) | Raw EGG band with no estimate (frames) |
| --- | ---: | ---: | ---: | ---: |
| f2nw0000 | 0.00% (0/415) | 5 | 0.00% (0/390) | 12 |
| f4nw0000 | 0.00% (0/402) | 13 | 0.00% (0/370) | 21 |
| f5nw0000 | 0.00% (0/421) | 5 | 0.00% (0/405) | 19 |

The raw EGG band also included 31 frames with supplied unvoiced labels and 10 with supplied uncertainty labels. The positive-label disagreements over 20% were confined to the halving candidate shown above. The 96 ambiguous frames and six frames where both EGG readers were unvoiced were kept out of the EGG-supported scores.

## KEELE uncertainty and voiced/unvoiced scores

KEELE's original −1 flag means periodic speech without an EGG reference. Its mirror converted the flag to −20,000 by taking the reciprocal of −1 sample at 20 kHz. The adapter restores −1. Other negative values carry an EGG F0 where speech periodicity is unclear. Both states are masked in the primary comparison. [Original paper](https://doi.org/10.21437/Eurospeech.1995-191).

Benchmark command above. One cache-only benchmark run.

**Run** — `make bench-keele-fda` (KEELE first scoring pass) on 2026-11-20 at `a797b7b5` (analyzer revision).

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

**Run** — `make bench-keele-fda` (KEELE first scoring pass) on 2026-11-20 at `a797b7b5` (analyzer revision).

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

Benchmark command above. KEELE rows from the first run, FDA rows from the rerun.

**Run** — `make bench-keele-fda` (KEELE first pass and FDA scoring rerun) on 2026-11-20 at `a797b7b5` (shared analyzer revision).

| Corpus group | Recordings / speakers (counts) | Scored (frames) | Reference voiced (frames) | Analyzer voiced (frames) | Mutual voiced (frames) | V/UV agreement (%) | Voiced precision (%) | Voiced recall (%) | Missing (%) | False voiced (%) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| KEELE all | 10 / 10 | 32,491 | 16,960 | 15,399 | 15,190 | 93.91 | 98.64 | 89.56 | 10.44 | 1.35 |
| KEELE female | 5 / 5 | 16,229 | 8,604 | 7,946 | 7,891 | 95.27 | 99.31 | 91.71 | 8.29 | 0.72 |
| KEELE male | 5 / 5 | 16,262 | 8,356 | 7,453 | 7,299 | 92.55 | 97.93 | 87.35 | 12.65 | 1.95 |
| FDA all | 100 / 2 | 32,659 | 12,347 | 12,063 | 11,499 | 95.68 | 95.32 | 93.13 | 6.87 | 2.78 |
| FDA female | 50 / 1 | 18,352 | 6,547 | 6,429 | 6,163 | 96.46 | 95.86 | 94.13 | 5.87 | 2.25 |
| FDA male | 50 / 1 | 14,307 | 5,800 | 5,634 | 5,336 | 94.67 | 94.71 | 92.00 | 8.00 | 3.50 |

Benchmark command above. KEELE rows from the first run, FDA rows from the rerun.

**Run** — `make bench-keele-fda` (KEELE first pass and FDA scoring rerun) on 2026-11-20 at `a797b7b5` (shared analyzer revision).

| Corpus group | Gross pitch error (%) | Octave errors (% and frames) | Fine bias (Hz) | Fine absolute bias (Hz) | Fine MAE (Hz) | Fine RMSE (Hz) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| KEELE all | 0.90 | 0.61% (93/15,190) | +0.17 | 0.17 | 2.19 | 4.11 |
| KEELE female | 1.09 | 0.71% (56/7,891) | +0.42 | 0.42 | 2.57 | 4.99 |
| KEELE male | 0.70 | 0.51% (37/7,299) | -0.09 | 0.09 | 1.79 | 2.88 |
| FDA all | 0.50 | 0.07% (8/11,499) | +0.45 | 0.45 | 2.54 | 4.63 |
| FDA female | 0.60 | 0.13% (8/6,163) | +0.47 | 0.47 | 3.49 | 5.86 |
| FDA male | 0.37 | 0.00% (0/5,336) | +0.42 | 0.42 | 1.44 | 2.59 |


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
