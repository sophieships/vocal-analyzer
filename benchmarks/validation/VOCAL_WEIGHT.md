# Vocal weight · EGG contact and matched phonation contrasts

**The evidence does not support a user-facing Weight axis.** These recordings test contact
quotient (CQ) and synthetic phonation differences. None supplies blinded
listener judgments of perceived weight. The [listener study
preregistration](../../docs/science/vocal-weight-protocol.md) defines the
separate perceptual test. The [quality guide](../../docs/user/en/quality.md)
rules out inferring strain or technique safety from the sound. Speaker effort
is a separate self-report.

## Findings

- **Whole vowels.** At 220 to below 300 Hz the expected association of
  lower H1–H2 with greater contact reverses after correction on /i/ and /u/.
  The signed correlations change from 0.245 to −0.113 and from 0.206 to
  −0.114. These are pooled correlations. They do not imply a reversal for
  each speaker. The /a/ result stays positive.
- **Tracking.** In speech, median within-speaker Spearman correlation for
  negated corrected `H1*-H2*` falls from 0.475 below 160 Hz to 0.097 at
  220 Hz and above. Only six speakers contribute to the high band.
  In SVD the corresponding high-band correlations are 0.050 for negated
  `H1*-H2*` and 0.118 for negated `H1*-A3*`. No high-band microphone cue
  has a positive correlation above 0.20 in either table.
- **Matched vowels.** The level-adjusted Balance+A3 composite orders CQ
  across recordings with mean speaker concordance 0.587, 0.581 and 0.617
  from low to high F0. The high-band result uses 281 pairs from 87 speakers.
  Alpha alone scores 0.620 there. Within a recording the composite scores
  0.525 at high F0, with an interval spanning chance. Across speech
  recordings the same high-band comparison has only 46 pairs. Different
  vowels and consonants remain possible explanations there.
- **Synthetic control.** At high F0 the median signed normal minus breathy
  difference remains positive for negated `H1*-A3*` (+4.89 dB) and nearly
  vanishes for negated `H1*-H2*` (−0.28 dB). The first result does not
  transfer to strong within-speaker tracking of contact. OPENGLOT I has
  creaky and whispery settings but no pressed setting.

## Reproduction and inputs

**Run** — `make bench-vocal-weight` on 2026-12-11 at `e7ebed0da` with
Python 3.11. Run after [contributor setup](../../CONTRIBUTING.md#set-up).
Set `VOCAL_ANALYZER_DATA_DIR` and `VOCAL_ANALYZER_CONFIG_DIR` to temporary
directories. The command retrieves
missing public inputs, checks the cache and writes `rows.json` and
`tables.md` under `benchmarks/.artifacts/vocal-weight/`. Set
`VOCAL_WEIGHT_ARGS="--workers 8"` to choose the process count. Keep
recordings and per-unit data local. Only aggregates appear below.

- [Saarbrücken Voice Database](SVD_EGG.md), Zenodo 16874898, CC BY 4.0.
  Use the same 268 one-per-speaker sessions, all /a i u/ low, normal, high
  and glide tasks including short files. Verify the 6,432 member names,
  sizes and CRCs against one pinned SHA-256. Of 3,216 pairs, discard 32
  repeats of byte-identical microphone files within speaker, keeping the
  first in that task order. 2,816 files from 264 speakers supply whole-file
  CQ medians. Three of those have no eligible excerpt.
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
- [OPENGLOT I](OPENGLOT.md), *Speech Communication* (2019),
  DOI 10.1016/j.specom.2019.01.005, research use with citation. Use the
  pinned 336 pressure signals, zero human speakers. Match each of three
  non-normal conditions to normal on the same synthetic vowel and nominal
  F0. Six vowels and 14 F0 settings yield 84 pairs per contrast. No listener
  ordering is assumed.

## Measurement and scoring

The [hybrid reader](egg_contact.py) operates on native EGG. Apply a
zero-phase fourth-order 30–5,000 Hz Butterworth band-pass. Orient the
steeper flank as closure only at a median derivative ratio of at least
2:1 in voiced 20 ms blocks. Refine smoothed derivative peaks on the
unsmoothed derivative. CQ is the fraction of a closure-to-closure period
from the positive derivative peak to the first falling crossing after the
maximum at 3/7 of the cycle range above its minimum. Its complement is
the remaining fraction of the period. This threshold estimate depends on
electrode contact and waveform shape.

Require cycle F0 of 50–1,200 Hz within 50 cents of EGG autocorrelation,
amplitude above the file noise floor, and both hybrid and 35% crossing
quotients strictly between zero and one. Average CQ and take median F0 over
at least three valid cycle midpoints per 40 ms frame, every 10 ms.
Whole-file SVD diagnostics use medians over eligible frames and the entire
microphone waveform. The raw and corrected columns use the same files.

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
  Require five measured excerpts per speaker in the band and variation
  on both axes. SVD tracking mixes vowels within speaker.
- **Concordance** cells give the mean of speaker-specific fractions ordered
  correctly (pairs/speakers). Match within speaker, band and, for SVD,
  vowel. Require ≤50 cents and ≤1 dB original RMS difference. Greedily
  take disjoint pairs in ascending sum of squared differences scaled by
  those tolerances, breaking ties in input order. Form between-recording
  and within-recording sets independently. Skip equal CQ and missing
  readings. Count tied predictions as 0.5. Chance is 0.5. The composite
  interval uses 5,000 percentile bootstrap draws of speakers with fixed
  predictions, seed 11403. Small speaker counts make intervals unstable.
- **Synthetic differences** give the median signed normal minus alternative
  (pairs), in dB except slope in dB/octave. A dash denotes no estimate.
  Positive values mean a larger oriented cue for normal phonation.

## Recorded inputs and 160 ms excerpts

| Corpus | Files | Speakers | Kept files | Kept speakers | <160 | 160 to <220 | ≥220 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| svd | 3184 | 268 | 2813 | 264 | 7338 | 5412 | 5609 |
| ptdb | 800 | 20 | 491 | 18 | 1462 | 978 | 129 |
| arctic | 600 | 3 | 594 | 3 | 2138 | 1393 | 19 |

## SVD whole recordings · pooled 220 to <300 Hz

| Vowel | Files | Speakers | Raw rho | Corrected rho |
| --- | --- | --- | --- | --- |
| a | 211 | 115 | 0.258 | 0.261 |
| i | 262 | 123 | 0.245 | -0.113 |
| u | 271 | 127 | 0.206 | -0.114 |

## SVD vowels

### Median within-speaker Spearman rho

| Cue | <160 | 160 to <220 | ≥220 |
| --- | --- | --- | --- |
| EGG F0 | 0.164 (7321/149) | 0.229 (5325/192) | -0.038 (5594/141) |
| RMS level | 0.050 (7321/149) | -0.161 (5325/192) | -0.175 (5594/141) |
| `-(H1-H2)` | 0.434 (7320/149) | -0.015 (5325/192) | -0.062 (5594/141) |
| `-(H1*-H2*)` | 0.185 (7320/149) | 0.055 (5325/192) | 0.050 (5594/141) |
| `-(H1*-A3*)` | 0.184 (7320/149) | 0.104 (5325/192) | 0.118 (5594/141) |
| Slope | 0.080 (7321/149) | 0.320 (5325/192) | 0.087 (5594/141) |
| Alpha | -0.037 (7321/149) | -0.137 (5325/192) | -0.254 (5594/141) |
| -Hammarberg | 0.021 (7321/149) | 0.154 (5325/192) | -0.031 (5594/141) |
| CPPS | 0.099 (7321/149) | 0.007 (5325/192) | 0.000 (5141/141) |
| HNR | 0.151 (7321/149) | 0.108 (5325/192) | 0.100 (5594/141) |
| Balance | 0.041 (7321/149) | 0.160 (5325/192) | -0.066 (5594/141) |
| Balance+A3 | 0.065 (7320/149) | 0.149 (5325/192) | -0.024 (5594/141) |

### Between recordings · mean within-speaker concordance

| Cue | <160 | 160 to <220 | ≥220 |
| --- | --- | --- | --- |
| EGG F0 | 0.566 (390/97) | 0.442 (276/92) | 0.496 (281/87) |
| RMS level | 0.520 (390/97) | 0.494 (276/92) | 0.503 (281/87) |
| `-(H1-H2)` | 0.634 (390/97) | 0.550 (276/92) | 0.558 (281/87) |
| `-(H1*-H2*)` | 0.594 (390/97) | 0.504 (276/92) | 0.521 (281/87) |
| `-(H1*-A3*)` | 0.595 (390/97) | 0.545 (276/92) | 0.560 (281/87) |
| Slope | 0.518 (390/97) | 0.479 (276/92) | 0.543 (281/87) |
| Alpha | 0.570 (390/97) | 0.537 (276/92) | 0.620 (281/87) |
| -Hammarberg | 0.550 (390/97) | 0.550 (276/92) | 0.561 (281/87) |
| CPPS | 0.506 (390/97) | 0.596 (276/92) | 0.589 (259/79) |
| HNR | 0.479 (390/97) | 0.452 (276/92) | 0.531 (281/87) |
| Balance | 0.559 (390/97) | 0.546 (276/92) | 0.587 (281/87) |
| Balance+A3 | 0.587 (390/97) | 0.581 (276/92) | 0.617 (281/87) |
| Balance+A3 95% CI | 0.519 to 0.658 | 0.503 to 0.659 | 0.540 to 0.694 |

### Within recordings · mean within-speaker concordance

| Cue | <160 | 160 to <220 | ≥220 |
| --- | --- | --- | --- |
| EGG F0 | 0.513 (2555/151) | 0.490 (1914/198) | 0.508 (1914/142) |
| RMS level | 0.540 (2555/151) | 0.488 (1914/198) | 0.501 (1914/142) |
| `-(H1-H2)` | 0.585 (2555/151) | 0.566 (1914/198) | 0.561 (1914/142) |
| `-(H1*-H2*)` | 0.553 (2555/151) | 0.505 (1914/198) | 0.523 (1914/142) |
| `-(H1*-A3*)` | 0.514 (2555/151) | 0.485 (1914/198) | 0.488 (1914/142) |
| Slope | 0.536 (2555/151) | 0.495 (1914/198) | 0.517 (1914/142) |
| Alpha | 0.531 (2555/151) | 0.523 (1914/198) | 0.524 (1914/142) |
| -Hammarberg | 0.515 (2555/151) | 0.500 (1914/198) | 0.537 (1914/142) |
| CPPS | 0.520 (2555/151) | 0.528 (1914/198) | 0.547 (1757/141) |
| HNR | 0.507 (2555/151) | 0.499 (1914/198) | 0.524 (1914/142) |
| Balance | 0.560 (2555/151) | 0.501 (1914/198) | 0.519 (1914/142) |
| Balance+A3 | 0.554 (2555/151) | 0.490 (1914/198) | 0.525 (1914/142) |
| Balance+A3 95% CI | 0.526 to 0.582 | 0.457 to 0.523 | 0.495 to 0.556 |

## PTDB-TUG and ARCTIC speech

### Median within-speaker Spearman rho

| Cue | <160 | 160 to <220 | ≥220 |
| --- | --- | --- | --- |
| EGG F0 | -0.093 (3599/16) | -0.182 (2363/12) | -0.099 (144/6) |
| RMS level | 0.204 (3599/16) | 0.046 (2363/12) | -0.018 (144/6) |
| `-(H1-H2)` | 0.364 (3599/16) | 0.160 (2363/12) | 0.181 (144/6) |
| `-(H1*-H2*)` | 0.475 (3598/16) | 0.188 (2363/12) | 0.097 (144/6) |
| `-(H1*-A3*)` | 0.025 (3598/16) | 0.016 (2363/12) | 0.039 (144/6) |
| Slope | -0.082 (3599/16) | -0.102 (2363/12) | -0.089 (144/6) |
| Alpha | 0.206 (3599/16) | 0.082 (2363/12) | 0.172 (144/6) |
| -Hammarberg | 0.049 (3599/16) | 0.015 (2363/12) | 0.141 (144/6) |
| CPPS | 0.227 (3599/16) | 0.149 (2363/12) | 0.040 (144/6) |
| HNR | -0.163 (3599/16) | -0.121 (2363/12) | -0.103 (144/6) |
| Balance | 0.070 (3599/16) | 0.004 (2363/12) | 0.097 (144/6) |
| Balance+A3 | 0.076 (3598/16) | -0.007 (2363/12) | 0.047 (144/6) |

### Between recordings · mean within-speaker concordance

| Cue | <160 | 160 to <220 | ≥220 |
| --- | --- | --- | --- |
| EGG F0 | 0.491 (1583/15) | 0.527 (1074/12) | 0.255 (46/6) |
| RMS level | 0.486 (1583/15) | 0.485 (1074/12) | 0.362 (46/6) |
| `-(H1-H2)` | 0.566 (1583/15) | 0.598 (1074/12) | 0.655 (46/6) |
| `-(H1*-H2*)` | 0.584 (1583/15) | 0.609 (1074/12) | 0.681 (46/6) |
| `-(H1*-A3*)` | 0.540 (1583/15) | 0.476 (1074/12) | 0.566 (46/6) |
| Slope | 0.532 (1583/15) | 0.432 (1074/12) | 0.351 (46/6) |
| Alpha | 0.490 (1583/15) | 0.481 (1074/12) | 0.680 (46/6) |
| -Hammarberg | 0.549 (1583/15) | 0.492 (1074/12) | 0.543 (46/6) |
| CPPS | 0.521 (1583/15) | 0.546 (1074/12) | 0.622 (46/6) |
| HNR | 0.468 (1583/15) | 0.510 (1074/12) | 0.408 (46/6) |
| Balance | 0.531 (1583/15) | 0.461 (1074/12) | 0.573 (46/6) |
| Balance+A3 | 0.538 (1583/15) | 0.456 (1074/12) | 0.560 (46/6) |
| Balance+A3 95% CI | 0.476 to 0.616 | 0.360 to 0.518 | 0.388 to 0.763 |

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
