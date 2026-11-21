# Hillenbrand 1995 natural-speech formant validation

The research-local suite scored 1,668 isolated /hVd/ tokens (925.75 s) from 139
speakers. The cohort includes 45 men, 48 women and 46 children. Each table is
from one complete run of `make bench-hillenbrand` on 20 Nov 2026 on Linux
x86-64 with Python 3.11.16 and Parselmouth 0.4.7. A run on macOS arm64 gives
values that match or differ by up to 0.9 Hz and diagnostic counts that differ by one or
two tokens: for example, 90 of 759 evaluable tokens have a matching judge-window
sample on macOS, against 89 of 760 here.
The corpus provides human-edited LPC formant references. [1995 vowel study](https://doi.org/10.1121/1.411872)

## Findings

- Saved F4 had a mean signed error of +24.4 Hz, a mean absolute error of 162.1 Hz
  and a median signed error of +13.4 Hz. Of 1,425 F4 labels, 1,417 had a saved
  estimate. The median absolute error was 74.5 Hz. The published table had
  243 unmeasurable F4 values. The saved estimator missed 8 labeled values.
- The whole-recording median screen flagged 29 broad-pole candidates.
  At least one voiced sample met all four conditions in the judge window for
  23 of those candidates. Across the full corpus, 89 of 760
  evaluable tokens had a matching sample in that window. The frame-level result
  measures evidence for the pattern from #1351 on natural vowels (#1357).
- On common F4 pairs, ceiling search changed MAE from 187.8 Hz to
  157.3 Hz for women (505 tokens), from 189.0 Hz to
  167.0 Hz for children (466 tokens), and from 144.9 Hz to
  162.7 Hz for men (446 tokens). The search selected a ceiling for all
  tokens and tried reduced order on 108. See the [ceiling comparisons](HILLENBRAND_CEILING.md).
- The judge-window F2 MAE was 43.5 Hz, compared with 130.4 Hz for whole-recording
  medians against the same steady-state labels. The difference includes the
  change in time support. Whole-recording formants remain the continuity baseline.
- The highest F0 bin contains 116 tokens above 260 Hz. In this bin, saved F3
  MAE was 88.2 Hz and saved F4 MAE was 168.5 Hz.

## Method

The study clips last 0.330–0.859 s. The suite calls the saved analysis stages
directly on the original mono 16 kHz WAV samples, below the 1 s intake minimum.
Both whole-recording legs use the shipped adaptive pitch, voicing and voiced
formant medians. The heuristic leg disables only the ceiling search. A selected
ceiling is an estimator setting. Its value has no independent reference in the
corpus. `tokens.csv` in the local run output gives both ceilings, the search
flags, saved F1–F5 medians, F4 bandwidth, F4 error and diagnostic flags per token.

The study’s steady-state formants are point labels. The judge window is built
around the two marks with a 40 ms minimum and stays within the annotated
vowel nucleus. One recorded judge mark falls outside the nucleus and is
excluded from its window. The aligned per-vowel path measures F1–F3 there. The F4
column for the same window uses a diagnostic median sampled on the 5 ms grid with
pitch voicing and the same ceiling. The 20%, 50% and 80% rows sample in-band formants
from the same Burg track at the specified fractions of the annotated vowel duration.
The trajectory test gives the selected and heuristic tracks distinct outputs
and checks the selected track's F1–F3 estimates at all three fractions.
`vowdata.dat` supplies all scoring references and F0 bins. All listener outcomes
are included. The adapter retains the other tables for local inspection. The
pinned data use `ei` in table and WAV token IDs. The mirror README spells it
`ey`, which is the canonical spelling used in the report.

Each error cell gives bias / MAE / RMSE in Hz, then reference missing / estimate
missing / within tolerance in %. Bias is the mean of estimate minus label. Estimate
missing uses labeled tokens as the denominator. Error and tolerance rates use
paired measurements. The tolerance is the larger of 80 Hz or 3% for F1, 120 Hz or
3% for F2, 150 Hz or 3% for F3, and 180 Hz or 4% for F4. These are the comparison
limits requested in #1364 and the default F4 limit. The gold-standard manifest
also defines its own suite overrides. The study labeled peaks in LPC spectra
using interactive editing. The study reports a mean absolute difference of
21.1 ms between judge marks. The pinned timing table yields 20.21 ms. On the
10% formant remeasurement, mean absolute differences were
about 12–60 Hz after excluding unresolved mergers.
This run reports deviations descriptively ahead of any baseline bless cycle.
The results describe isolated English vowels. Connected speech requires its own
reference measurements. [1995 vowel study, measurement reliability](https://doi.org/10.1121/1.411872)

The median candidate screen uses whole-recording F3, F4, F5 and F4 bandwidth
medians, which can come from different frames. The judge-window diagnostic
requires F4 bandwidth of at least 900 Hz, F4 below its negative tolerance,
Burg F5 within the F4 label's tolerance, and Burg F3 within its own label's
tolerance at the same voiced time. A token is evaluable when both labels are
present and at least one voiced time in the judge window supplies all four
track values. The two cohort counts show the full diagnostic and its overlap
with the median screen.

## Sources and reproducibility

The archive at mirror revision `7fee5b548ad3898b1d0be3755253f1cb33ad083d` is
21,748,822 bytes. Its SHA-256 is
`2560548591e3a726c88549b6dc9d226995616c26874d601c69fee8b9eee9d730`.
See the [research-local cache convention](CORPUS_SOURCING.md#research-local-cache).
The archive stays local. This report publishes computed aggregates.

See the [judge-window table](HILLENBRAND_ALIGNED.md) and the
[20%, 50% and 80% point tables](HILLENBRAND_TRAJECTORY.md).

## Whole-recording error by cohort, vowel and reference F0 bin

### Saved

| Split | Stratum | Tokens | F1 | F2 | F3 | F4 |
| --- | --- | ---: | --- | --- | --- | --- |
| Overall | All tokens | 1668 | -14.6 / 34.3 / 52.8 / 0.0% / 0.0% / 89.3% | +37.9 / 130.4 / 190.0 / 0.6% / 0.0% / 60.6% | +18.5 / 88.2 / 181.9 / 2.5% / 0.0% / 86.8% | +24.4 / 162.1 / 312.8 / 14.6% / 0.6% / 77.9% |
| Cohort | men | 540 | -9.6 / 25.4 / 37.5 / 0.0% / 0.0% / 94.6% | +47.2 / 114.8 / 163.8 / 0.0% / 0.0% / 65.7% | +36.7 / 83.0 / 203.8 / 1.5% / 0.0% / 88.9% | +32.9 / 162.7 / 329.3 / 17.4% / 0.0% / 76.7% |
| Cohort | women | 576 | -14.9 / 36.8 / 54.4 / 0.0% / 0.0% / 88.0% | +37.3 / 135.7 / 194.5 / 0.3% / 0.0% / 59.4% | +10.4 / 71.1 / 119.0 / 2.8% / 0.0% / 90.0% | +17.9 / 157.3 / 295.1 / 11.8% / 0.6% / 78.8% |
| Cohort | children | 552 | -19.2 / 40.3 / 62.8 / 0.0% / 0.0% / 85.3% | +29.4 / 140.4 / 208.4 / 1.4% / 0.0% / 56.8% | +8.8 / 111.4 / 210.9 / 3.1% / 0.0% / 81.3% | +23.4 / 167.0 / 315.2 / 14.7% / 1.1% / 78.1% |
| Vowel | ae | 139 | +20.6 / 26.6 / 37.9 / 0.0% / 0.0% / 95.0% | -204.0 / 207.2 / 262.9 / 0.0% / 0.0% / 31.7% | -11.8 / 106.0 / 192.5 / 3.6% / 0.0% / 77.6% | +6.9 / 202.4 / 370.1 / 31.7% / 0.0% / 75.8% |
| Vowel | ah | 139 | -51.3 / 60.4 / 88.5 / 0.0% / 0.0% / 72.7% | +70.1 / 87.9 / 126.5 / 2.2% / 0.0% / 77.9% | +31.7 / 107.8 / 252.2 / 0.0% / 0.0% / 88.5% | -3.7 / 230.5 / 427.7 / 20.9% / 0.0% / 74.5% |
| Vowel | aw | 139 | -12.0 / 33.3 / 52.4 / 0.0% / 0.0% / 89.9% | +130.6 / 135.8 / 170.2 / 2.2% / 0.0% / 50.7% | +20.6 / 61.8 / 115.8 / 0.7% / 0.0% / 92.8% | +58.1 / 113.5 / 181.1 / 12.2% / 0.0% / 83.6% |
| Vowel | eh | 139 | -31.2 / 41.1 / 63.5 / 0.0% / 0.0% / 87.8% | -41.9 / 65.1 / 152.6 / 0.0% / 0.0% / 85.6% | +35.7 / 86.3 / 155.7 / 0.0% / 0.0% / 84.2% | -11.0 / 176.2 / 300.4 / 18.0% / 0.9% / 73.5% |
| Vowel | er | 139 | -4.5 / 26.9 / 37.0 / 0.0% / 0.0% / 95.0% | +28.8 / 62.1 / 86.6 / 0.0% / 0.0% / 83.5% | +119.9 / 150.0 / 370.3 / 10.8% / 0.0% / 84.7% | +120.2 / 248.1 / 522.7 / 9.4% / 0.0% / 76.2% |
| Vowel | ey | 139 | -49.6 / 52.9 / 69.2 / 0.0% / 0.0% / 80.6% | +33.4 / 67.5 / 87.1 / 0.0% / 0.0% / 80.6% | +35.8 / 99.0 / 153.1 / 5.0% / 0.0% / 79.5% | +35.9 / 219.1 / 382.3 / 18.7% / 2.7% / 63.6% |
| Vowel | ih | 139 | +17.7 / 22.7 / 31.2 / 0.0% / 0.0% / 97.1% | -160.3 / 161.8 / 192.4 / 0.0% / 0.0% / 35.3% | -26.3 / 73.9 / 132.9 / 0.0% / 0.0% / 90.6% | -20.8 / 155.0 / 292.0 / 12.2% / 0.0% / 81.1% |
| Vowel | iy | 139 | +11.2 / 18.1 / 25.2 / 0.0% / 0.0% / 98.6% | -57.2 / 64.2 / 99.5 / 0.0% / 0.0% / 86.3% | -76.7 / 115.5 / 205.3 / 8.6% / 0.0% / 80.3% | +8.7 / 155.5 / 265.4 / 10.8% / 0.8% / 77.2% |
| Vowel | oa | 139 | -38.4 / 47.3 / 63.9 / 0.0% / 0.0% / 75.5% | +39.6 / 60.6 / 82.6 / 1.4% / 0.0% / 81.8% | +9.9 / 64.9 / 100.1 / 0.0% / 0.0% / 92.1% | +18.5 / 87.0 / 139.0 / 13.7% / 0.0% / 88.3% |
| Vowel | oo | 139 | +6.3 / 19.9 / 27.6 / 0.0% / 0.0% / 98.6% | +306.8 / 308.9 / 355.5 / 0.0% / 0.0% / 15.8% | +33.0 / 72.6 / 121.1 / 0.0% / 0.0% / 88.5% | +50.5 / 112.1 / 200.4 / 9.4% / 0.0% / 81.7% |
| Vowel | uh | 139 | -44.0 / 49.6 / 66.7 / 0.0% / 0.0% / 80.6% | +266.7 / 270.5 / 300.9 / 0.7% / 0.0% / 13.8% | +42.0 / 72.7 / 121.2 / 0.0% / 0.0% / 88.5% | +37.0 / 164.8 / 267.3 / 10.1% / 1.6% / 71.5% |
| Vowel | uw | 139 | -0.0 / 12.4 / 16.4 / 0.0% / 0.0% / 100.0% | +47.0 / 72.0 / 95.2 / 0.7% / 0.0% / 84.8% | +10.2 / 58.0 / 102.4 / 0.7% / 0.0% / 92.8% | -17.6 / 103.9 / 209.6 / 7.9% / 0.8% / 85.0% |
| F0 bin | <180 Hz | 552 | -9.8 / 25.2 / 36.9 / 0.0% / 0.0% / 94.9% | +45.4 / 113.7 / 161.8 / 0.0% / 0.0% / 66.3% | +37.1 / 82.7 / 202.8 / 1.6% / 0.0% / 89.5% | +33.3 / 164.4 / 333.4 / 16.7% / 0.0% / 76.7% |
| F0 bin | 180-<220 Hz | 422 | -17.1 / 41.0 / 60.7 / 0.0% / 0.0% / 85.1% | +29.0 / 131.4 / 187.0 / 0.9% / 0.0% / 61.7% | +18.9 / 79.0 / 131.5 / 3.6% / 0.0% / 85.5% | +31.4 / 151.9 / 287.0 / 16.6% / 1.1% / 79.6% |
| F0 bin | 220-260 Hz | 578 | -18.5 / 38.6 / 58.8 / 0.0% / 0.0% / 86.5% | +36.7 / 144.4 / 214.0 / 0.5% / 0.0% / 54.1% | +4.0 / 100.3 / 192.0 / 2.9% / 0.0% / 84.3% | +19.2 / 165.9 / 308.2 / 11.8% / 0.4% / 77.6% |
| F0 bin | >260 Hz | 116 | -9.2 / 31.2 / 53.9 / 0.0% / 0.0% / 91.4% | +40.7 / 137.1 / 198.0 / 2.6% / 0.0% / 61.9% | -0.2 / 88.2 / 180.8 / 0.0% / 0.0% / 90.5% | -13.7 / 168.5 / 323.9 / 11.2% / 1.9% / 79.2% |
| Cohort and F0 | men, <180 Hz | 522 | -9.7 / 24.9 / 36.8 / 0.0% / 0.0% / 95.0% | +47.4 / 114.1 / 161.7 / 0.0% / 0.0% / 66.1% | +37.9 / 82.9 / 206.2 / 1.3% / 0.0% / 89.1% | +32.4 / 163.1 / 331.0 / 16.3% / 0.0% / 76.7% |
| Cohort and F0 | men, 180-<220 Hz | 17 | -4.5 / 40.8 / 55.6 / 0.0% / 0.0% / 82.4% | +38.9 / 135.7 / 219.9 / 0.0% / 0.0% / 58.8% | +3.6 / 89.8 / 115.0 / 5.9% / 0.0% / 81.2% | +58.8 / 143.3 / 227.6 / 47.1% / 0.0% / 77.8% |
| Cohort and F0 | men, 220-260 Hz | 1 | -9.8 / 9.8 / 9.8 / 0.0% / 0.0% / 100.0% | +122.8 / 122.8 / 122.8 / 0.0% / 0.0% / 0.0% | -31.9 / 31.9 / 31.9 / 0.0% / 0.0% / 100.0% | - / - / - / 100.0% / - / - |
| Cohort and F0 | women, <180 Hz | 30 | -11.1 / 29.5 / 38.8 / 0.0% / 0.0% / 93.3% | +10.5 / 107.8 / 163.6 / 0.0% / 0.0% / 70.0% | +22.3 / 78.6 / 124.2 / 6.7% / 0.0% / 96.4% | +50.8 / 189.1 / 376.3 / 23.3% / 0.0% / 78.3% |
| Cohort and F0 | women, 180-<220 Hz | 254 | -15.8 / 39.6 / 54.7 / 0.0% / 0.0% / 86.6% | +25.5 / 125.4 / 179.6 / 0.4% / 0.0% / 63.6% | +10.0 / 60.6 / 89.6 / 2.8% / 0.0% / 89.9% | +31.4 / 137.7 / 270.9 / 14.6% / 0.9% / 82.3% |
| Cohort and F0 | women, 220-260 Hz | 270 | -15.0 / 36.2 / 57.1 / 0.0% / 0.0% / 88.1% | +50.2 / 151.2 / 213.1 / 0.4% / 0.0% / 53.5% | +9.7 / 80.7 / 143.1 / 2.6% / 0.0% / 88.6% | +13.2 / 166.4 / 294.9 / 8.1% / 0.0% / 75.8% |
| Cohort and F0 | women, >260 Hz | 22 | -10.2 / 21.4 / 30.3 / 0.0% / 0.0% / 95.5% | +52.2 / 101.8 / 154.7 / 0.0% / 0.0% / 68.2% | +8.4 / 63.5 / 77.4 / 0.0% / 0.0% / 100.0% | -113.9 / 220.5 / 422.0 / 9.1% / 5.0% / 78.9% |
| Cohort and F0 | children, 180-<220 Hz | 151 | -20.7 / 43.4 / 70.2 / 0.0% / 0.0% / 82.8% | +34.0 / 141.1 / 195.0 / 2.0% / 0.0% / 58.8% | +36.1 / 109.4 / 183.4 / 4.6% / 0.0% / 78.5% | +29.4 / 177.1 / 316.4 / 16.6% / 1.6% / 75.0% |
| Cohort and F0 | children, 220-260 Hz | 307 | -21.6 / 40.8 / 60.3 / 0.0% / 0.0% / 85.0% | +24.6 / 138.4 / 214.9 / 0.7% / 0.0% / 54.8% | -1.0 / 117.8 / 226.9 / 3.3% / 0.0% / 80.5% | +24.9 / 165.5 / 320.3 / 14.7% / 0.8% / 79.2% |
| Cohort and F0 | children, >260 Hz | 94 | -8.9 / 33.5 / 58.1 / 0.0% / 0.0% / 90.4% | +37.9 / 145.7 / 207.2 / 3.2% / 0.0% / 60.4% | -2.3 / 93.9 / 197.3 / 0.0% / 0.0% / 88.3% | +9.6 / 156.4 / 296.6 / 11.7% / 1.2% / 79.3% |

## Saved F4 and broad-pole diagnostic (#1357)

| Cohort | Tokens | F4 labels | Compared | Median signed error (Hz) | Median abs. error (Hz) | B4 >600 Hz | F4-F3 <=400 Hz | F4 low | F5 matches | Median candidates | Window evaluable | Window matches | Candidates with window match |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| all | 1668 | 1425 | 1417 | +13.4 | 74.5 | 424 | 13 | 131 | 216 | 29 | 760 | 89 | 23 |
| men | 540 | 446 | 446 | +2.5 | 72.2 | 100 | 7 | 47 | 86 | 11 | 307 | 43 | 8 |
| women | 576 | 508 | 505 | +21.8 | 76.3 | 151 | 2 | 47 | 89 | 14 | 254 | 40 | 11 |
| children | 552 | 471 | 466 | +20.6 | 74.7 | 173 | 4 | 37 | 41 | 4 | 199 | 6 | 4 |
