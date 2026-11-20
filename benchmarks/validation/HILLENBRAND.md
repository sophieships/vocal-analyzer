# Hillenbrand 1995 natural-speech formant validation

The research-local suite scored 1,668 isolated /hVd/ tokens (925.75 s) from 139
speakers. The cohort includes 45 men, 48 women and 46 children. Each table is
from one complete run of `make bench-hillenbrand` on 20 Nov 2026 on Linux
x86-64 with Python 3.11.16 and Parselmouth 0.4.7. The corpus
provides human-edited LPC formant references. [1995 vowel study](https://doi.org/10.1121/1.411872)

## Findings

- Saved F4 had a mean signed error of +24.4 Hz, a mean absolute error of 162.1 Hz
  and a median signed error of +13.4 Hz. Of 1,425 F4 labels, 1,417 had a saved
  estimate. The median absolute error was 74.5 Hz. The published table had
  243 unmeasurable F4 values. The saved estimator missed 8 labeled values.
- Twenty-nine tokens met the broad-pole signature from #1351, including
  11 from men, 14 from women and 4 from children. That is 2.0% of paired F4
  observations and 22.1% of the 131 F4 estimates below the negative tolerance.
  This answers #1357. The large negative errors seen in the synthetic probe
  also occur on real vowels, and the typical signed error here is positive.
- Relative to the pitch-based ceiling heuristic, the search lowered saved F4
  MAE from 188.4 Hz to 157.3 Hz for women and from 190.6 Hz to 167.0 Hz for
  children. It raised MAE from 144.9 Hz to 162.7 Hz for men. The tables show the
  downstream effect for every formant and the selected ceiling counts. The
  search selected a ceiling for all tokens and tried reduced order on 108.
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

The study’s steady-state formants are point labels. The judge window spans both
steady-state marks with a 40 ms minimum, shifting the window inside the annotated
vowel if needed. The aligned per-vowel path measures F1–F3 in that window. The F4
column for the same window uses a diagnostic median sampled on the 5 ms grid with
pitch voicing and the same ceiling. The 20%, 50% and 80% rows sample in-band formants
from the same Burg track at the specified fractions of the annotated vowel duration.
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
using interactive editing. Two judges’ steady-state marks differed by an average
of 21.1 ms. On the 10% formant remeasurement, mean absolute differences were
about 12–60 Hz after excluding unresolved mergers.
This run reports deviations descriptively ahead of any baseline bless cycle.
The results describe isolated English vowels. Connected speech requires its own
reference measurements. [1995 vowel study, measurement reliability](https://doi.org/10.1121/1.411872)

The broad-pole diagnostic requires a median F4 bandwidth of at least 900 Hz,
saved F4 below its negative tolerance, Burg F5 within tolerance of the F4 label,
and saved F3 within tolerance of its label. The table also counts the broader
suspect indicators from #1357. A token-level signature can come from medians over
different frames. Missing reference values and unavailable estimates limit how
many tokens can be evaluated for the full signature.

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
| F0 bin | 180–<220 Hz | 422 | -17.1 / 41.0 / 60.7 / 0.0% / 0.0% / 85.1% | +29.0 / 131.4 / 187.0 / 0.9% / 0.0% / 61.7% | +18.9 / 79.0 / 131.5 / 3.6% / 0.0% / 85.5% | +31.4 / 151.9 / 287.0 / 16.6% / 1.1% / 79.6% |
| F0 bin | 220–260 Hz | 578 | -18.5 / 38.6 / 58.8 / 0.0% / 0.0% / 86.5% | +36.7 / 144.4 / 214.0 / 0.5% / 0.0% / 54.1% | +4.0 / 100.3 / 192.0 / 2.9% / 0.0% / 84.3% | +19.2 / 165.9 / 308.2 / 11.8% / 0.4% / 77.6% |
| F0 bin | >260 Hz | 116 | -9.2 / 31.2 / 53.9 / 0.0% / 0.0% / 91.4% | +40.7 / 137.1 / 198.0 / 2.6% / 0.0% / 61.9% | -0.2 / 88.2 / 180.8 / 0.0% / 0.0% / 90.5% | -13.7 / 168.5 / 323.9 / 11.2% / 1.9% / 79.2% |
| Cohort and F0 | men, <180 Hz | 522 | -9.7 / 24.9 / 36.8 / 0.0% / 0.0% / 95.0% | +47.4 / 114.1 / 161.7 / 0.0% / 0.0% / 66.1% | +37.9 / 82.9 / 206.2 / 1.3% / 0.0% / 89.1% | +32.4 / 163.1 / 331.0 / 16.3% / 0.0% / 76.7% |
| Cohort and F0 | men, 180–<220 Hz | 17 | -4.5 / 40.8 / 55.6 / 0.0% / 0.0% / 82.4% | +38.9 / 135.7 / 219.9 / 0.0% / 0.0% / 58.8% | +3.6 / 89.8 / 115.0 / 5.9% / 0.0% / 81.2% | +58.8 / 143.3 / 227.6 / 47.1% / 0.0% / 77.8% |
| Cohort and F0 | men, 220–260 Hz | 1 | -9.8 / 9.8 / 9.8 / 0.0% / 0.0% / 100.0% | +122.8 / 122.8 / 122.8 / 0.0% / 0.0% / 0.0% | -31.9 / 31.9 / 31.9 / 0.0% / 0.0% / 100.0% | — / — / — / 100.0% / — / — |
| Cohort and F0 | women, <180 Hz | 30 | -11.1 / 29.5 / 38.8 / 0.0% / 0.0% / 93.3% | +10.5 / 107.8 / 163.6 / 0.0% / 0.0% / 70.0% | +22.3 / 78.6 / 124.2 / 6.7% / 0.0% / 96.4% | +50.8 / 189.1 / 376.3 / 23.3% / 0.0% / 78.3% |
| Cohort and F0 | women, 180–<220 Hz | 254 | -15.8 / 39.6 / 54.7 / 0.0% / 0.0% / 86.6% | +25.5 / 125.4 / 179.6 / 0.4% / 0.0% / 63.6% | +10.0 / 60.6 / 89.6 / 2.8% / 0.0% / 89.9% | +31.4 / 137.7 / 270.9 / 14.6% / 0.9% / 82.3% |
| Cohort and F0 | women, 220–260 Hz | 270 | -15.0 / 36.2 / 57.1 / 0.0% / 0.0% / 88.1% | +50.2 / 151.2 / 213.1 / 0.4% / 0.0% / 53.5% | +9.7 / 80.7 / 143.1 / 2.6% / 0.0% / 88.6% | +13.2 / 166.4 / 294.9 / 8.1% / 0.0% / 75.8% |
| Cohort and F0 | women, >260 Hz | 22 | -10.2 / 21.4 / 30.3 / 0.0% / 0.0% / 95.5% | +52.2 / 101.8 / 154.7 / 0.0% / 0.0% / 68.2% | +8.4 / 63.5 / 77.4 / 0.0% / 0.0% / 100.0% | -113.9 / 220.5 / 422.0 / 9.1% / 5.0% / 78.9% |
| Cohort and F0 | children, 180–<220 Hz | 151 | -20.7 / 43.4 / 70.2 / 0.0% / 0.0% / 82.8% | +34.0 / 141.1 / 195.0 / 2.0% / 0.0% / 58.8% | +36.1 / 109.4 / 183.4 / 4.6% / 0.0% / 78.5% | +29.4 / 177.1 / 316.4 / 16.6% / 1.6% / 75.0% |
| Cohort and F0 | children, 220–260 Hz | 307 | -21.6 / 40.8 / 60.3 / 0.0% / 0.0% / 85.0% | +24.6 / 138.4 / 214.9 / 0.7% / 0.0% / 54.8% | -1.0 / 117.8 / 226.9 / 3.3% / 0.0% / 80.5% | +24.9 / 165.5 / 320.3 / 14.7% / 0.8% / 79.2% |
| Cohort and F0 | children, >260 Hz | 94 | -8.9 / 33.5 / 58.1 / 0.0% / 0.0% / 90.4% | +37.9 / 145.7 / 207.2 / 3.2% / 0.0% / 60.4% | -2.3 / 93.9 / 197.3 / 0.0% / 0.0% / 88.3% | +9.6 / 156.4 / 296.6 / 11.7% / 1.2% / 79.3% |

### Saved, heuristic ceiling

| Split | Stratum | Tokens | F1 | F2 | F3 | F4 |
| --- | --- | ---: | --- | --- | --- | --- |
| Overall | All tokens | 1668 | -15.4 / 33.6 / 52.7 / 0.0% / 0.0% / 89.7% | +3.1 / 146.8 / 232.3 / 0.6% / 0.0% / 59.9% | -48.7 / 100.1 / 203.5 / 2.5% / 0.0% / 85.7% | -87.1 / 175.5 / 340.7 / 14.6% / 0.0% / 77.8% |
| Cohort | men | 540 | -12.1 / 24.9 / 36.5 / 0.0% / 0.0% / 95.4% | +32.4 / 111.8 / 155.9 / 0.0% / 0.0% / 67.0% | -14.1 / 64.0 / 108.6 / 1.5% / 0.0% / 92.5% | -67.4 / 144.9 / 258.7 / 17.4% / 0.0% / 77.8% |
| Cohort | women | 576 | -15.3 / 35.5 / 52.9 / 0.0% / 0.0% / 88.7% | +6.2 / 154.5 / 239.2 / 0.3% / 0.0% / 57.8% | -39.1 / 96.2 / 192.8 / 2.8% / 0.0% / 85.7% | -88.7 / 188.4 / 369.4 / 11.8% / 0.0% / 77.6% |
| Cohort | children | 552 | -18.9 / 40.3 / 64.6 / 0.0% / 0.0% / 85.1% | -29.2 / 173.3 / 282.7 / 1.4% / 0.0% / 55.0% | -93.1 / 140.0 / 274.3 / 3.1% / 0.0% / 79.1% | -104.2 / 190.6 / 375.0 / 14.7% / 0.0% / 78.1% |
| Vowel | ae | 139 | +20.0 / 27.9 / 40.2 / 0.0% / 0.0% / 94.2% | -282.5 / 283.2 / 378.1 / 0.0% / 0.0% / 24.5% | -132.2 / 165.8 / 295.3 / 3.6% / 0.0% / 73.1% | -212.1 / 265.5 / 464.7 / 31.7% / 0.0% / 66.3% |
| Vowel | ah | 139 | -47.0 / 55.9 / 86.3 / 0.0% / 0.0% / 77.0% | +52.5 / 78.7 / 104.0 / 2.2% / 0.0% / 80.9% | -65.9 / 114.2 / 273.5 / 0.0% / 0.0% / 86.3% | -185.5 / 257.6 / 507.3 / 20.9% / 0.0% / 77.3% |
| Vowel | aw | 139 | -12.8 / 30.6 / 49.3 / 0.0% / 0.0% / 90.6% | +114.5 / 121.9 / 153.3 / 2.2% / 0.0% / 58.1% | -8.2 / 54.8 / 94.6 / 0.7% / 0.0% / 93.5% | +11.3 / 100.2 / 187.0 / 12.2% / 0.0% / 89.3% |
| Vowel | eh | 139 | -34.1 / 43.2 / 68.0 / 0.0% / 0.0% / 87.8% | -106.2 / 123.7 / 266.7 / 0.0% / 0.0% / 78.4% | -83.1 / 149.6 / 306.4 / 0.0% / 0.0% / 76.3% | -191.7 / 272.9 / 453.1 / 18.0% / 0.0% / 64.0% |
| Vowel | er | 139 | -12.6 / 23.2 / 32.5 / 0.0% / 0.0% / 95.7% | -2.8 / 60.1 / 79.7 / 0.0% / 0.0% / 86.3% | +24.5 / 62.9 / 81.8 / 10.8% / 0.0% / 91.9% | -15.5 / 98.6 / 204.0 / 9.4% / 0.0% / 88.9% |
| Vowel | ey | 139 | -49.8 / 52.8 / 69.3 / 0.0% / 0.0% / 79.9% | -30.2 / 99.0 / 196.1 / 0.0% / 0.0% / 79.9% | -55.0 / 121.4 / 198.8 / 5.0% / 0.0% / 75.8% | -200.7 / 306.1 / 504.1 / 18.7% / 0.0% / 58.4% |
| Vowel | ih | 139 | +18.0 / 22.6 / 30.9 / 0.0% / 0.0% / 97.1% | -218.2 / 220.2 / 324.9 / 0.0% / 0.0% / 28.1% | -104.7 / 136.2 / 266.2 / 0.0% / 0.0% / 83.5% | -133.8 / 220.1 / 383.9 / 12.2% / 0.0% / 68.0% |
| Vowel | iy | 139 | +12.6 / 19.1 / 28.8 / 0.0% / 0.0% / 98.6% | -98.0 / 101.0 / 193.9 / 0.0% / 0.0% / 79.1% | -176.0 / 188.1 / 302.2 / 8.6% / 0.0% / 65.4% | -146.6 / 227.5 / 406.4 / 10.8% / 0.0% / 70.2% |
| Vowel | oa | 139 | -40.8 / 47.5 / 64.9 / 0.0% / 0.0% / 75.5% | +34.6 / 59.4 / 82.7 / 1.4% / 0.0% / 82.5% | -12.9 / 51.1 / 64.6 / 0.0% / 0.0% / 97.8% | -1.8 / 67.8 / 93.5 / 13.7% / 0.0% / 93.3% |
| Vowel | oo | 139 | +6.1 / 19.5 / 27.5 / 0.0% / 0.0% / 98.6% | +294.5 / 296.6 / 341.1 / 0.0% / 0.0% / 18.0% | +17.8 / 58.8 / 80.9 / 0.0% / 0.0% / 93.5% | +25.8 / 92.4 / 132.1 / 9.4% / 0.0% / 86.5% |
| Vowel | uh | 139 | -43.9 / 48.9 / 66.0 / 0.0% / 0.0% / 81.3% | +241.8 / 245.3 / 277.7 / 0.7% / 0.0% / 18.8% | +6.6 / 58.9 / 100.0 / 0.0% / 0.0% / 94.2% | -21.2 / 164.1 / 288.2 / 10.1% / 0.0% / 76.8% |
| Vowel | uw | 139 | -0.9 / 12.4 / 16.8 / 0.0% / 0.0% / 100.0% | +43.2 / 69.0 / 91.9 / 0.7% / 0.0% / 84.8% | -1.1 / 45.5 / 66.4 / 0.7% / 0.0% / 95.7% | -34.2 / 84.7 / 149.8 / 7.9% / 0.0% / 89.1% |
| F0 bin | <180 Hz | 552 | -12.0 / 24.8 / 36.4 / 0.0% / 0.0% / 95.5% | +24.2 / 117.1 / 182.8 / 0.0% / 0.0% / 67.6% | -18.3 / 66.9 / 119.2 / 1.6% / 0.0% / 92.3% | -71.6 / 148.1 / 269.0 / 16.7% / 0.0% / 77.2% |
| F0 bin | 180–<220 Hz | 422 | -18.3 / 39.7 / 60.4 / 0.0% / 0.0% / 85.8% | -2.9 / 143.3 / 225.9 / 0.9% / 0.0% / 60.8% | -31.3 / 88.8 / 175.5 / 3.6% / 0.0% / 87.2% | -57.7 / 160.6 / 313.5 / 16.6% / 0.0% / 79.5% |
| F0 bin | 220–260 Hz | 578 | -17.8 / 38.0 / 58.7 / 0.0% / 0.0% / 86.9% | -10.0 / 171.5 / 267.0 / 0.5% / 0.0% / 52.0% | -81.5 / 131.7 / 262.9 / 2.9% / 0.0% / 80.0% | -106.3 / 199.0 / 385.7 / 11.8% / 0.0% / 77.5% |
| F0 bin | >260 Hz | 116 | -9.5 / 32.0 / 57.4 / 0.0% / 0.0% / 90.5% | -11.2 / 178.5 / 277.4 / 2.6% / 0.0% / 59.3% | -93.3 / 142.3 / 267.8 / 0.0% / 0.0% / 77.6% | -162.3 / 232.8 / 458.6 / 11.2% / 0.0% / 76.7% |
| Cohort and F0 | men, <180 Hz | 522 | -12.1 / 24.7 / 36.3 / 0.0% / 0.0% / 95.6% | +32.2 / 111.0 / 155.2 / 0.0% / 0.0% / 67.6% | -15.0 / 63.1 / 108.5 / 1.3% / 0.0% / 92.8% | -69.9 / 146.1 / 261.0 / 16.3% / 0.0% / 77.3% |
| Cohort and F0 | men, 180–<220 Hz | 17 | -11.6 / 32.4 / 42.7 / 0.0% / 0.0% / 88.2% | +32.1 / 134.7 / 178.1 / 0.0% / 0.0% / 52.9% | +11.1 / 95.0 / 116.6 / 5.9% / 0.0% / 81.2% | +52.7 / 85.7 / 100.5 / 47.1% / 0.0% / 100.0% |
| Cohort and F0 | men, 220–260 Hz | 1 | -3.8 / 3.8 / 3.8 / 0.0% / 0.0% / 100.0% | +161.1 / 161.1 / 161.1 / 0.0% / 0.0% / 0.0% | +30.7 / 30.7 / 30.7 / 0.0% / 0.0% / 100.0% | — / — / — / 100.0% / — / — |
| Cohort and F0 | women, <180 Hz | 30 | -9.5 / 27.2 / 36.6 / 0.0% / 0.0% / 93.3% | -114.7 / 223.7 / 442.9 / 0.0% / 0.0% / 66.7% | -80.3 / 135.7 / 243.1 / 6.7% / 0.0% / 82.1% | -103.8 / 186.7 / 390.6 / 23.3% / 0.0% / 73.9% |
| Cohort and F0 | women, 180–<220 Hz | 254 | -17.2 / 38.1 / 52.9 / 0.0% / 0.0% / 88.2% | +15.0 / 124.0 / 176.2 / 0.4% / 0.0% / 64.0% | -11.8 / 69.5 / 123.1 / 2.8% / 0.0% / 89.5% | -48.1 / 151.2 / 300.0 / 14.6% / 0.0% / 80.6% |
| Cohort and F0 | women, 220–260 Hz | 270 | -14.5 / 35.0 / 55.8 / 0.0% / 0.0% / 88.5% | +15.4 / 170.2 / 246.1 / 0.4% / 0.0% / 50.9% | -57.4 / 114.2 / 233.8 / 2.6% / 0.0% / 83.7% | -112.8 / 213.4 / 400.5 / 8.1% / 0.0% / 75.4% |
| Cohort and F0 | women, >260 Hz | 22 | -11.6 / 22.0 / 31.8 / 0.0% / 0.0% / 90.9% | -43.8 / 218.8 / 357.3 / 0.0% / 0.0% / 59.1% | -74.4 / 131.6 / 218.2 / 0.0% / 0.0% / 72.7% | -211.6 / 285.3 / 570.0 / 9.1% / 0.0% / 75.0% |
| Cohort and F0 | children, 180–<220 Hz | 151 | -21.0 / 43.2 / 72.5 / 0.0% / 0.0% / 81.5% | -37.6 / 177.3 / 295.6 / 2.0% / 0.0% / 56.1% | -69.4 / 121.2 / 244.0 / 4.6% / 0.0% / 84.0% | -82.1 / 182.1 / 344.8 / 16.6% / 0.0% / 76.2% |
| Cohort and F0 | children, 220–260 Hz | 307 | -20.8 / 40.7 / 61.3 / 0.0% / 0.0% / 85.3% | -32.9 / 172.7 / 284.4 / 0.7% / 0.0% / 53.1% | -103.2 / 147.6 / 286.7 / 3.3% / 0.0% / 76.8% | -100.2 / 185.3 / 371.2 / 14.7% / 0.0% / 79.4% |
| Cohort and F0 | children, >260 Hz | 94 | -9.0 / 34.3 / 61.9 / 0.0% / 0.0% / 90.4% | -3.3 / 168.7 / 254.4 / 3.2% / 0.0% / 59.3% | -97.7 / 144.8 / 278.1 / 0.0% / 0.0% / 78.7% | -150.4 / 220.1 / 427.4 / 11.7% / 0.0% / 77.1% |

## Saved F4 and broad-pole signature (#1357)

| Cohort | Tokens | F4 labels | Compared | Median signed error (Hz) | Median abs. error (Hz) | B4 >600 Hz | F4–F3 ≤400 Hz | F4 low | F5 matches | Signature |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| all | 1668 | 1425 | 1417 | +13.4 | 74.5 | 424 | 13 | 131 | 216 | 29 |
| men | 540 | 446 | 446 | +2.5 | 72.2 | 100 | 7 | 47 | 86 | 11 |
| women | 576 | 508 | 505 | +21.8 | 76.3 | 151 | 2 | 47 | 89 | 14 |
| children | 552 | 471 | 466 | +20.6 | 74.7 | 173 | 4 | 37 | 41 | 4 |

## Selected ceilings

| Ceiling (Hz) | Men | Women | Children |
| ---: | ---: | ---: | ---: |
| 4500 | 85 | 12 | 12 |
| 4750 | 89 | 26 | 11 |
| 5000 | 126 | 55 | 37 |
| 5250 | 87 | 74 | 50 |
| 5500 | 58 | 135 | 89 |
| 5750 | 29 | 92 | 63 |
| 6000 | 24 | 85 | 107 |
| 6250 | 14 | 44 | 69 |
| 6500 | 28 | 53 | 114 |
| Missing | 0 | 0 | 0 |
