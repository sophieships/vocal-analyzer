# Vocal weight · EGG contact and matched phonation contrasts

**The evidence does not support a user-facing Weight axis.** These recordings test contact
quotient (CQ) and synthetic phonation differences. None supplies blinded
listener judgments of perceived weight. The [listener study
preregistration](../../docs/science/vocal-weight-protocol.md) defines the
separate perceptual test. The [quality guide](../../docs/user/en/quality.md)
rules out inferring strain or technique safety from the sound. Speaker effort
is a separate self-report.

## Findings

An earlier single-microphone CQ benchmark reported within-speaker Spearman
rho at ≥220 Hz of 0.194 for speech and 0.190 for sustained vowels, using a
different estimator and excerpt selection.

- **Whole vowels.** At 220 to below 300 Hz, lower H1–H2 is associated with
  greater contact on /i/ and /u/. Formant correction removes the clear
  positive association. Both corrected 95% intervals include zero, so the
  data do not establish a reversal. The paired drop in pooled rho is 0.367
  on /i/ and 0.297 on /u/, with both intervals above zero. The /a/
  association remains positive.
- **Tracking.** At ≥220 Hz the strongest SVD cue within speaker and vowel
  is `-(H1-H2)` (median speaker rho 0.203). Corrected `-(H1*-H2*)` scores
  −0.004 and `-(H1*-A3*)` scores −0.022. In speech, corrected
  `-(H1*-H2*)` falls from 0.482 below 160 Hz to 0.029 at ≥220 Hz.
  Balance+A3 leads high-band speech at 0.190. Of 438 high-band speech
  excerpts, 436 from ten speakers qualify for tracking.
- **Matched vowels.** With original RMS levels matched within 1 dB,
  Balance+A3 orders CQ between recordings with mean speaker concordance
  0.592, 0.582 and 0.608 from low to high F0. At ≥220 Hz, Alpha scores
  0.611 (95% CI 0.540 to 0.684) and Balance+A3 scores 0.608 (0.536 to
  0.680) on 337 pairs from 95 speakers. Within recordings, Balance+A3
  scores 0.529. Contact differences are small. Median absolute CQ
  difference is 0.008 (IQR 0.004–0.016) across the 2,247 high-band
  within-recording pairs versus 0.031 (0.013–0.056) between recordings.
  The 150 high-band speech pairs lack vowel matching.
- **Synthetic control.** At ≥220 Hz, the median normal minus breathy
  difference is +7.49 dB for `-(H1-H2)` and −0.28 dB for `-(H1*-H2*)`.
  The contrast collapses at the formant correction step. The +4.89 dB
  difference for `-(H1*-A3*)` does not transfer to strong contact tracking.
  OPENGLOT I has creaky and whispery settings but no pressed setting.

## Reproduction and inputs

**Run** — `make bench-vocal-weight` on 2026-12-12 at `ff50d74fb` with
Python 3.11. Run after [contributor setup](../../CONTRIBUTING.md#set-up).
Set `VOCAL_ANALYZER_DATA_DIR` and `VOCAL_ANALYZER_CONFIG_DIR` to temporary
directories. The command retrieves missing public inputs (about 3 GB
with an empty cache), verifies them and writes `rows.json` and `tables.md`
under `benchmarks/.artifacts/vocal-weight/`. Set
`VOCAL_WEIGHT_ARGS="--workers 9"` to reproduce the process count. Keep
recordings and per-unit data local. Only aggregates appear below.

- [Saarbrücken Voice Database](SVD_EGG.md), Zenodo 16874898, CC BY 4.0.
  Use the same 268 one-per-speaker sessions, all /a i u/ low, normal, high
  and glide tasks including short files. Verify the 6,432 member names,
  sizes and CRCs against one pinned SHA-256. Of 3,216 pairs, discard 32
  repeats of byte-identical microphone files within speaker, keeping the
  first in that task order. 3,126 files from 268 speakers supply whole-file
  CQ medians. Sixteen of those have no eligible excerpt.
- [PTDB-TUG](ptdb_tug.py), Pirker et al. (2011), ODbL 1.0, and
  [CMU ARCTIC](arctic_egg.py), Kominek and Black (2004), CMU ARCTIC
  license. The [selection](vocal_weight_prompts.csv) fixes 40 MIC/LAR
  pairs per PTDB speaker and 200 WAVEGG originals per ARCTIC speaker.
  PTDB pins hash the concatenated binary SHA-256 digests of MIC then LAR
  in prompt order per speaker. ARCTIC uses the three archive pins in
  [the channel audit](arctic_egg_derive.py), speech first and EGG second.
  These selections have no aligned vowel labels. Speech comparisons match
  pitch and level only. The [PVQD](pvqd.py) cache contains 296 rated
  recordings. Its ratings supply neither paired weight judgments nor CQ.
- The public [AVID effort suite](AVID.md) varies vocal intensity, so its
  effort labels cannot serve as level-matched weight judgments.
- [OPENGLOT I](OPENGLOT.md), [Alku et al. (2019)](https://doi.org/10.1016/j.specom.2019.01.005),
  *Speech Communication*, research use with citation. Use the
  pinned 336 pressure signals, zero human speakers. Match each of three
  non-normal conditions to normal on the same synthetic vowel and nominal
  F0. Six vowels and 14 F0 settings yield 84 pairs per contrast. No listener
  ordering is assumed.

## Measurement and scoring

The [hybrid reader](egg_contact.py) operates on native EGG. Apply a
zero-phase fourth-order 30–5,000 Hz Butterworth band-pass.
Fix closure polarity using the [dEGG convention](egg_f0.py). SVD and
PTDB-TUG use positive peaks and ARCTIC uses negative peaks. All files
with at least 2:1 median derivative asymmetry in voiced blocks agreed
within each corpus. Requiring that asymmetry excluded 96 of 101 PTDB
files with median EGG F0 ≥220 Hz. Fixed polarity retains near-symmetric
waveforms without selecting on closure sharpness.

Refine smoothed derivative peaks on the unsmoothed derivative.
CQ is the fraction of a closure-to-closure period
from the positive derivative peak to the first falling crossing after the
maximum at 3/7 of the cycle range above its minimum
([Howard, 1995](https://doi.org/10.1016/S0892-1997%2805%2980250-4)).
The estimate depends on electrode contact and waveform shape.

Require cycle F0 of 50–1,200 Hz within 50 cents of EGG autocorrelation,
amplitude above the file noise floor, and both hybrid and 35% crossing
quotients strictly between zero and one. Set the floor to twice the 20th
percentile of unvoiced 20 ms block ranges, capped at 10% of the median
voiced range. Use zero if either group is absent. Average CQ and take
median F0 over at least three valid cycle midpoints per 40 ms frame,
every 10 ms.
Whole-file SVD diagnostics use medians over eligible frames and the entire
microphone waveform. The raw and corrected columns correlate
CQ with negated H1–H2 before and after correction on identical files.
Resample speakers with all their files together for both correlations and
their paired difference. All intervals use the 2.5th and 97.5th percentiles
of 5,000 speaker bootstrap draws (seed 11403).

For excerpts take 13 consecutive usable frame centers, their median CQ
and F0, and the corresponding 160 ms of sound. Shift by the file's
closure-to-microphone delay from the LPC residual. Skip missing delays,
gaps and incomplete windows. Start the next window after the preceding
one. The inventory counts recordings with at least one excerpt and then
excerpts per F0 band. This selection favors regular, well-recorded cycles.
The analysis unit, deduplication, corpora and split define this baseline.
Values from other segment lengths or fitted CQ predictors are not comparable.

Use the [pressure extractors](openglot_report.py) after downsampling
recorded sound to 16 kHz and scaling each input to RMS 0.05. Microphone
pitch drives harmonic extraction. EGG F0 supplies reference strata and
matching. The EGG F0 and pre-scaling RMS rows are nuisance controls.
Recorded RMS in dBFS is uncalibrated and cannot establish equal emitted
SPL or perceived loudness. Short excerpts bypass application ingest limits.
Exclude CPPS outside 60–330 Hz. OPENGLOT I stays at 8 kHz. The diagnostic
4 kHz Burg ceiling can misidentify F3, and the full 5 kHz alpha and
Hammarberg bands are unavailable. The harmonic differences test sensitivity
to phonation, without a source-accuracy claim.

Orient cues as printed before scoring. Balance averages spectral slope,
alpha ratio and negated Hammarberg index. Balance+A3 adds negated `H1*-A3*`
as a fourth equally weighted term. For each term subtract the fitted
linear effect of original RMS dB and divide by residual standard deviation.
Fit on speaker-by-vowel centered values, centering by speaker alone for
speech. Intercepts cancel within comparisons. Fit separately for SVD and
speech with two-fold cross-validation by speaker. The first byte of
SHA-256 of `corpus:speaker` modulo two assigns the fold. Each speaker is
scored only with coefficients learned on the opposite fold. This is
exploratory cross-validation on public data, with no independent listener
holdout.

- **Tracking** cells give the median speaker correlation (excerpts/speakers).
  Rank within speaker and band, separately for each SVD vowel. Require
  five measured excerpts and variation on both axes per group. Average
  eligible vowel correlations equally within speaker before taking the
  median across speakers.
- **Concordance** cells give the mean of speaker-specific fractions ordered
  correctly (pairs/speakers). Match within speaker, band and, for SVD,
  vowel. Require ≤50 cents and ≤1 dB original RMS difference. Greedily
  take disjoint pairs in ascending sum of squared differences scaled by
  those tolerances, breaking ties in input order. Form between-recording
  and within-recording sets independently. Skip equal CQ and missing
  readings. Count tied predictions as 0.5. Chance is 0.5. Hold predictions fixed
  when resampling speakers for the Alpha and Balance+A3 intervals.
  Small speaker counts make intervals unstable.
- **Synthetic differences** give the median signed normal minus alternative
  (pairs), in dB except slope in dB/octave. A dash denotes no estimate.
  Positive values mean a larger oriented cue for normal phonation.

## Recorded inputs and 160 ms excerpts

| Corpus | Files | Speakers | Kept files | Kept speakers | <160 | 160 to <220 | ≥220 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| svd | 3184 | 268 | 3110 | 268 | 7921 | 5763 | 6532 |
| ptdb | 800 | 20 | 770 | 20 | 1830 | 1722 | 419 |
| arctic | 600 | 3 | 594 | 3 | 2138 | 1393 | 19 |

## SVD whole recordings · pooled 220 to <300 Hz

| Vowel | Files | Speakers | Raw rho | 95% CI | Corrected rho | 95% CI | Raw minus corrected | 95% CI |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| a | 249 | 126 | 0.192 | 0.039 to 0.347 | 0.236 | 0.090 to 0.381 | -0.044 | -0.096 to 0.008 |
| i | 304 | 135 | 0.252 | 0.112 to 0.385 | -0.114 | -0.253 to 0.033 | 0.367 | 0.102 to 0.616 |
| u | 294 | 133 | 0.210 | 0.068 to 0.342 | -0.087 | -0.215 to 0.045 | 0.297 | 0.062 to 0.516 |

## SVD vowels

### Median within-speaker Spearman rho

| Cue | <160 | 160 to <220 | ≥220 |
| --- | --- | --- | --- |
| EGG F0 | 0.095 (7849/151) | 0.085 (5453/184) | -0.126 (6426/146) |
| RMS level | 0.190 (7849/151) | 0.014 (5453/184) | -0.088 (6426/146) |
| `-(H1-H2)` | 0.370 (7848/151) | 0.176 (5453/184) | 0.203 (6426/146) |
| `-(H1*-H2*)` | 0.240 (7848/151) | 0.058 (5453/184) | -0.004 (6426/146) |
| `-(H1*-A3*)` | 0.148 (7848/151) | 0.005 (5453/184) | -0.022 (6426/146) |
| Slope | 0.049 (7849/151) | 0.116 (5453/184) | -0.016 (6426/146) |
| Alpha | 0.100 (7849/151) | 0.114 (5453/184) | 0.042 (6426/146) |
| -Hammarberg | 0.083 (7849/151) | 0.080 (5453/184) | 0.102 (6426/146) |
| CPPS | 0.169 (7849/151) | 0.112 (5453/184) | 0.113 (5745/144) |
| HNR | 0.071 (7849/151) | 0.043 (5453/184) | -0.028 (6426/146) |
| Balance | 0.091 (7849/151) | 0.130 (5453/184) | 0.081 (6426/146) |
| Balance+A3 | 0.116 (7848/151) | 0.128 (5453/184) | 0.090 (6426/146) |

### Between recordings · mean within-speaker concordance

| Cue | <160 | 160 to <220 | ≥220 |
| --- | --- | --- | --- |
| EGG F0 | 0.552 (437/106) | 0.462 (302/97) | 0.496 (337/95) |
| RMS level | 0.520 (437/106) | 0.473 (302/97) | 0.490 (337/95) |
| `-(H1-H2)` | 0.641 (437/106) | 0.550 (302/97) | 0.545 (337/95) |
| `-(H1*-H2*)` | 0.615 (437/106) | 0.532 (302/97) | 0.510 (337/95) |
| `-(H1*-A3*)` | 0.591 (437/106) | 0.554 (302/97) | 0.542 (337/95) |
| Slope | 0.509 (437/106) | 0.483 (302/97) | 0.522 (337/95) |
| Alpha | 0.586 (437/106) | 0.541 (302/97) | 0.611 (337/95) |
| -Hammarberg | 0.554 (437/106) | 0.536 (302/97) | 0.551 (337/95) |
| CPPS | 0.497 (437/106) | 0.579 (302/97) | 0.566 (305/87) |
| HNR | 0.462 (437/106) | 0.455 (302/97) | 0.527 (337/95) |
| Balance | 0.560 (437/106) | 0.544 (302/97) | 0.572 (337/95) |
| Balance+A3 | 0.592 (437/106) | 0.582 (302/97) | 0.608 (337/95) |
| Alpha 95% CI | 0.525 to 0.649 | 0.462 to 0.618 | 0.540 to 0.684 |
| Balance+A3 95% CI | 0.526 to 0.657 | 0.507 to 0.654 | 0.536 to 0.680 |

### Within recordings · mean within-speaker concordance

| Cue | <160 | 160 to <220 | ≥220 |
| --- | --- | --- | --- |
| EGG F0 | 0.511 (2751/156) | 0.496 (2025/203) | 0.510 (2247/152) |
| RMS level | 0.545 (2751/156) | 0.490 (2025/203) | 0.487 (2247/152) |
| `-(H1-H2)` | 0.584 (2751/156) | 0.563 (2025/203) | 0.566 (2247/152) |
| `-(H1*-H2*)` | 0.551 (2751/156) | 0.501 (2025/203) | 0.533 (2247/152) |
| `-(H1*-A3*)` | 0.508 (2751/156) | 0.487 (2025/203) | 0.491 (2247/152) |
| Slope | 0.530 (2751/156) | 0.492 (2025/203) | 0.517 (2247/152) |
| Alpha | 0.521 (2751/156) | 0.516 (2025/203) | 0.521 (2247/152) |
| -Hammarberg | 0.515 (2751/156) | 0.495 (2025/203) | 0.537 (2247/152) |
| CPPS | 0.522 (2751/156) | 0.526 (2025/203) | 0.541 (2005/150) |
| HNR | 0.520 (2751/156) | 0.504 (2025/203) | 0.512 (2247/152) |
| Balance | 0.548 (2751/156) | 0.496 (2025/203) | 0.520 (2247/152) |
| Balance+A3 | 0.544 (2751/156) | 0.480 (2025/203) | 0.529 (2247/152) |
| Alpha 95% CI | 0.498 to 0.545 | 0.483 to 0.550 | 0.492 to 0.551 |
| Balance+A3 95% CI | 0.519 to 0.570 | 0.447 to 0.511 | 0.500 to 0.559 |

## PTDB-TUG and ARCTIC speech

### Median within-speaker Spearman rho

| Cue | <160 | 160 to <220 | ≥220 |
| --- | --- | --- | --- |
| EGG F0 | -0.016 (3961/17) | -0.271 (3110/16) | -0.051 (436/10) |
| RMS level | 0.276 (3961/17) | 0.037 (3110/16) | 0.088 (436/10) |
| `-(H1-H2)` | 0.325 (3961/17) | 0.234 (3110/16) | 0.173 (436/10) |
| `-(H1*-H2*)` | 0.482 (3960/17) | 0.233 (3110/16) | 0.029 (436/10) |
| `-(H1*-A3*)` | 0.015 (3960/17) | 0.030 (3110/16) | 0.078 (436/10) |
| Slope | -0.119 (3961/17) | -0.059 (3110/16) | 0.026 (436/10) |
| Alpha | 0.178 (3961/17) | 0.033 (3110/16) | 0.188 (436/10) |
| -Hammarberg | 0.004 (3961/17) | -0.020 (3110/16) | 0.136 (436/10) |
| CPPS | 0.174 (3961/17) | 0.149 (3110/16) | -0.007 (436/10) |
| HNR | -0.146 (3961/17) | -0.117 (3110/16) | -0.169 (436/10) |
| Balance | 0.058 (3961/17) | -0.035 (3110/16) | 0.160 (436/10) |
| Balance+A3 | 0.051 (3960/17) | -0.022 (3110/16) | 0.190 (436/10) |

### Between recordings · mean within-speaker concordance

| Cue | <160 | 160 to <220 | ≥220 |
| --- | --- | --- | --- |
| EGG F0 | 0.491 (1736/16) | 0.409 (1397/16) | 0.368 (150/10) |
| RMS level | 0.464 (1736/16) | 0.512 (1397/16) | 0.403 (150/10) |
| `-(H1-H2)` | 0.566 (1736/16) | 0.616 (1397/16) | 0.586 (150/10) |
| `-(H1*-H2*)` | 0.575 (1736/16) | 0.548 (1397/16) | 0.607 (150/10) |
| `-(H1*-A3*)` | 0.494 (1736/16) | 0.568 (1397/16) | 0.453 (150/10) |
| Slope | 0.483 (1736/16) | 0.560 (1397/16) | 0.483 (150/10) |
| Alpha | 0.527 (1736/16) | 0.504 (1397/16) | 0.542 (150/10) |
| -Hammarberg | 0.560 (1736/16) | 0.493 (1397/16) | 0.496 (150/10) |
| CPPS | 0.517 (1736/16) | 0.518 (1397/16) | 0.501 (150/10) |
| HNR | 0.489 (1736/16) | 0.463 (1397/16) | 0.407 (150/10) |
| Balance | 0.545 (1736/16) | 0.481 (1397/16) | 0.514 (150/10) |
| Balance+A3 | 0.556 (1736/16) | 0.506 (1397/16) | 0.482 (150/10) |
| Alpha 95% CI | 0.471 to 0.603 | 0.437 to 0.564 | 0.383 to 0.671 |
| Balance+A3 95% CI | 0.506 to 0.628 | 0.466 to 0.542 | 0.411 to 0.544 |

## OPENGLOT I · median paired difference

| Normal minus | Cue | <160 | 160 to <220 | ≥220 |
| --- | --- | --- | --- | --- |
| breathy | `-(H1-H2)` | +7.45 (18) | +7.64 (18) | +7.49 (48) |
| breathy | `-(H1*-H2*)` | +7.04 (18) | +6.75 (18) | -0.28 (48) |
| breathy | `-(H1*-A3*)` | +6.06 (18) | +5.40 (18) | +4.89 (48) |
| breathy | Slope | +1.72 (18) | +1.52 (18) | +1.23 (48) |
| breathy | Alpha | — | — | — |
| breathy | -Hammarberg | — | — | — |
| breathy | CPPS | +0.56 (18) | +0.49 (18) | +0.26 (36) |
| breathy | HNR | -1.55 (18) | -2.30 (18) | +0.00 (48) |
| creaky | `-(H1-H2)` | -2.21 (18) | -2.30 (18) | -2.25 (48) |
| creaky | `-(H1*-H2*)` | -2.29 (18) | -2.49 (18) | -2.80 (48) |
| creaky | `-(H1*-A3*)` | -5.40 (18) | -5.95 (18) | -7.39 (48) |
| creaky | Slope | -1.27 (18) | -1.12 (18) | -1.22 (48) |
| creaky | Alpha | — | — | — |
| creaky | -Hammarberg | — | — | — |
| creaky | CPPS | -0.13 (18) | -0.27 (18) | -0.44 (36) |
| creaky | HNR | -0.05 (18) | +0.40 (18) | +0.30 (48) |
| whispery | `-(H1-H2)` | +6.51 (18) | +6.70 (18) | +6.52 (48) |
| whispery | `-(H1*-H2*)` | +6.38 (18) | +6.05 (18) | +1.01 (48) |
| whispery | `-(H1*-A3*)` | +21.43 (18) | +6.06 (18) | +6.90 (48) |
| whispery | Slope | +2.91 (18) | +3.28 (18) | +2.41 (48) |
| whispery | Alpha | — | — | — |
| whispery | -Hammarberg | — | — | — |
| whispery | CPPS | +0.95 (18) | +0.55 (18) | +0.54 (36) |
| whispery | HNR | -2.00 (18) | -1.75 (18) | -0.45 (48) |
