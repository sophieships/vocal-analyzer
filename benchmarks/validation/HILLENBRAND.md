# Hillenbrand 1995 natural-speech formant validation

The research-local suite scored 1,668 isolated /hVd/ tokens (925.75 s) from 139
speakers. The cohort includes 45 men, 48 women and 46 children. Each table is
from one complete run of `make bench-hillenbrand` on 22 Nov 2026 on Linux
x86-64 with Python 3.11.16 and Parselmouth 0.4.7. Before the F4 refit, a run
on macOS arm64 gave values that matched or differed by up to 0.9 Hz and diagnostic
counts that differed by one or two tokens.
The corpus provides human-edited LPC formant references. [1995 vowel study](https://doi.org/10.1121/1.411872)

## Findings

- Saved F4 had a mean signed error of +42.1 Hz, a mean absolute error of 150.7 Hz
  and a median signed error of +19.3 Hz. Of 1,425 F4 labels, 1,417 had a saved
  estimate. The median absolute error was 72.5 Hz. The published table had
  243 unmeasurable F4 values. The saved estimator missed 8 labeled values.
- Without the F4 refit, the whole-recording median screen flagged 29 broad-pole
  candidates, and for 23 of them at least one voiced sample met all four
  conditions in the judge window. The refit took F4 from a four-formant
  fit on 52 tokens, 27 of those candidates among them, and the screen now flags 3.
  Across the full corpus, 60 of 760 evaluable tokens have a matching sample in
  the judge window, against 89 without the refit.
- On common F4 pairs, ceiling search changed MAE from 187.8 Hz to
  140.3 Hz for women (505 tokens), from 189.0 Hz to
  157.2 Hz for children (466 tokens), and from 144.9 Hz to
  155.6 Hz for men (446 tokens). The search selected a ceiling for all
  tokens, tried reduced order on 108 and took F4 from a four-formant refit on 52.
  See the [ceiling comparisons](HILLENBRAND_CEILING.md).
- The judge-window F2 MAE was 43.5 Hz, compared with 130.4 Hz for whole-recording
  medians against the same steady-state labels. The difference includes the
  change in time support. Whole-recording formants remain the continuity baseline.
- The highest F0 bin contains 116 tokens above 260 Hz. In this bin, saved F3
  MAE was 88.2 Hz and saved F4 MAE was 144.2 Hz.

## Method

The study clips last 0.330–0.859 s. The suite calls the saved analysis stages
directly on the original mono 16 kHz WAV samples, below the 1 s intake minimum.
Both whole-recording legs use the shipped adaptive pitch, voicing and voiced
formant medians. The saved leg searches across ceilings and fit orders and can adopt a
four-formant F4 refit; the heuristic leg uses the pitch-based ceiling and one
five-formant fit. A selected
ceiling is an estimator setting. Its value has no independent reference in the
corpus. `tokens.csv` in the local run output gives both ceilings, the search
flags, the saved F1–F4 medians (F4 from the refit where it is adopted), the winning
fit's F5 median, the bandwidth of the saved F4 (from the refit where it is adopted), the saved F4's error and diagnostic flags per token.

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
limits set for this study and the default F4 limit. The gold-standard manifest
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
See the [archive cache](CORPUS_SOURCING.md#hillenbrand-archive-cache).
The archive stays local. This report publishes computed aggregates.

See the [judge-window table](HILLENBRAND_ALIGNED.md) and the
[20%, 50% and 80% point tables](HILLENBRAND_TRAJECTORY.md).

## Whole-recording error by cohort, vowel and reference F0 bin

### Saved

**Run** — `make bench-hillenbrand` (Hillenbrand vowels) on 2026-11-22 at `0e50424ba`.

| Split | Stratum | Tokens | F1 | F2 | F3 | F4 |
| --- | --- | ---: | --- | --- | --- | --- |
| Overall | All tokens | 1668 | -14.6 / 34.3 / 52.8 / 0.0% / 0.0% / 89.3% | +37.9 / 130.4 / 190.0 / 0.6% / 0.0% / 60.6% | +18.5 / 88.2 / 181.9 / 2.5% / 0.0% / 86.8% | +42.1 / 150.7 / 294.5 / 14.6% / 0.6% / 79.5% |
| Cohort | men | 540 | -9.6 / 25.4 / 37.5 / 0.0% / 0.0% / 94.6% | +47.2 / 114.8 / 163.8 / 0.0% / 0.0% / 65.7% | +36.7 / 83.0 / 203.8 / 1.5% / 0.0% / 88.9% | +49.1 / 155.6 / 324.2 / 17.4% / 0.0% / 78.3% |
| Cohort | women | 576 | -14.9 / 36.8 / 54.4 / 0.0% / 0.0% / 88.0% | +37.3 / 135.7 / 194.5 / 0.3% / 0.0% / 59.4% | +10.4 / 71.1 / 119.0 / 2.8% / 0.0% / 90.0% | +40.3 / 140.3 / 263.5 / 11.8% / 0.6% / 81.2% |
| Cohort | children | 552 | -19.2 / 40.3 / 62.8 / 0.0% / 0.0% / 85.3% | +29.4 / 140.4 / 208.4 / 1.4% / 0.0% / 56.8% | +8.8 / 111.4 / 210.9 / 3.1% / 0.0% / 81.3% | +37.2 / 157.2 / 296.3 / 14.7% / 1.1% / 79.0% |
| Vowel | ae | 139 | +20.6 / 26.6 / 37.9 / 0.0% / 0.0% / 95.0% | -204.0 / 207.2 / 262.9 / 0.0% / 0.0% / 31.7% | -11.8 / 106.0 / 192.5 / 3.6% / 0.0% / 77.6% | +34.8 / 194.9 / 370.8 / 31.7% / 0.0% / 75.8% |
| Vowel | ah | 139 | -51.3 / 60.4 / 88.5 / 0.0% / 0.0% / 72.7% | +70.1 / 87.9 / 126.5 / 2.2% / 0.0% / 77.9% | +31.7 / 107.8 / 252.2 / 0.0% / 0.0% / 88.5% | +32.7 / 194.7 / 375.1 / 20.9% / 0.0% / 78.2% |
| Vowel | aw | 139 | -12.0 / 33.3 / 52.4 / 0.0% / 0.0% / 89.9% | +130.6 / 135.8 / 170.2 / 2.2% / 0.0% / 50.7% | +20.6 / 61.8 / 115.8 / 0.7% / 0.0% / 92.8% | +64.9 / 112.3 / 179.6 / 12.2% / 0.0% / 84.4% |
| Vowel | eh | 139 | -31.2 / 41.1 / 63.5 / 0.0% / 0.0% / 87.8% | -41.9 / 65.1 / 152.6 / 0.0% / 0.0% / 85.6% | +35.7 / 86.3 / 155.7 / 0.0% / 0.0% / 84.2% | +4.5 / 165.2 / 286.7 / 18.0% / 0.9% / 76.1% |
| Vowel | er | 139 | -4.5 / 26.9 / 37.0 / 0.0% / 0.0% / 95.0% | +28.8 / 62.1 / 86.6 / 0.0% / 0.0% / 83.5% | +119.9 / 150.0 / 370.3 / 10.8% / 0.0% / 84.7% | +145.8 / 222.5 / 487.5 / 9.4% / 0.0% / 77.8% |
| Vowel | ey | 139 | -49.6 / 52.9 / 69.2 / 0.0% / 0.0% / 80.6% | +33.4 / 67.5 / 87.1 / 0.0% / 0.0% / 80.6% | +35.8 / 99.0 / 153.1 / 5.0% / 0.0% / 79.5% | +63.8 / 197.2 / 359.4 / 18.7% / 2.7% / 66.4% |
| Vowel | ih | 139 | +17.7 / 22.7 / 31.2 / 0.0% / 0.0% / 97.1% | -160.3 / 161.8 / 192.4 / 0.0% / 0.0% / 35.3% | -26.3 / 73.9 / 132.9 / 0.0% / 0.0% / 90.6% | -0.1 / 144.2 / 280.9 / 12.2% / 0.0% / 83.6% |
| Vowel | iy | 139 | +11.2 / 18.1 / 25.2 / 0.0% / 0.0% / 98.6% | -57.2 / 64.2 / 99.5 / 0.0% / 0.0% / 86.3% | -76.7 / 115.5 / 205.3 / 8.6% / 0.0% / 80.3% | +36.1 / 139.8 / 229.9 / 10.8% / 0.8% / 79.7% |
| Vowel | oa | 139 | -38.4 / 47.3 / 63.9 / 0.0% / 0.0% / 75.5% | +39.6 / 60.6 / 82.6 / 1.4% / 0.0% / 81.8% | +9.9 / 64.9 / 100.1 / 0.0% / 0.0% / 92.1% | +23.6 / 87.3 / 139.7 / 13.7% / 0.0% / 88.3% |
| Vowel | oo | 139 | +6.3 / 19.9 / 27.6 / 0.0% / 0.0% / 98.6% | +306.8 / 308.9 / 355.5 / 0.0% / 0.0% / 15.8% | +33.0 / 72.6 / 121.1 / 0.0% / 0.0% / 88.5% | +54.8 / 107.9 / 192.4 / 9.4% / 0.0% / 82.5% |
| Vowel | uh | 139 | -44.0 / 49.6 / 66.7 / 0.0% / 0.0% / 80.6% | +266.7 / 270.5 / 300.9 / 0.7% / 0.0% / 13.8% | +42.0 / 72.7 / 121.2 / 0.0% / 0.0% / 88.5% | +51.2 / 160.9 / 260.6 / 10.1% / 1.6% / 72.4% |
| Vowel | uw | 139 | -0.0 / 12.4 / 16.4 / 0.0% / 0.0% / 100.0% | +47.0 / 72.0 / 95.2 / 0.7% / 0.0% / 84.8% | +10.2 / 58.0 / 102.4 / 0.7% / 0.0% / 92.8% | -12.3 / 101.1 / 207.4 / 7.9% / 0.8% / 86.6% |
| F0 bin | <180 Hz | 552 | -9.8 / 25.2 / 36.9 / 0.0% / 0.0% / 94.9% | +45.4 / 113.7 / 161.8 / 0.0% / 0.0% / 66.3% | +37.1 / 82.7 / 202.8 / 1.6% / 0.0% / 89.5% | +49.0 / 157.6 / 328.6 / 16.7% / 0.0% / 78.3% |
| F0 bin | 180-<220 Hz | 422 | -17.1 / 41.0 / 60.7 / 0.0% / 0.0% / 85.1% | +29.0 / 131.4 / 187.0 / 0.9% / 0.0% / 61.7% | +18.9 / 79.0 / 131.5 / 3.6% / 0.0% / 85.5% | +47.1 / 140.2 / 265.3 / 16.6% / 1.1% / 81.3% |
| F0 bin | 220-260 Hz | 578 | -18.5 / 38.6 / 58.8 / 0.0% / 0.0% / 86.5% | +36.7 / 144.4 / 214.0 / 0.5% / 0.0% / 54.1% | +4.0 / 100.3 / 192.0 / 2.9% / 0.0% / 84.3% | +37.2 / 153.0 / 285.1 / 11.8% / 0.4% / 79.1% |
| F0 bin | >260 Hz | 116 | -9.2 / 31.2 / 53.9 / 0.0% / 0.0% / 91.4% | +40.7 / 137.1 / 198.0 / 2.6% / 0.0% / 61.9% | -0.2 / 88.2 / 180.8 / 0.0% / 0.0% / 90.5% | +17.6 / 144.2 / 271.0 / 11.2% / 1.9% / 81.2% |
| Cohort and F0 | men, <180 Hz | 522 | -9.7 / 24.9 / 36.8 / 0.0% / 0.0% / 95.0% | +47.4 / 114.1 / 161.7 / 0.0% / 0.0% / 66.1% | +37.9 / 82.9 / 206.2 / 1.3% / 0.0% / 89.1% | +48.9 / 155.9 / 325.9 / 16.3% / 0.0% / 78.3% |
| Cohort and F0 | men, 180-<220 Hz | 17 | -4.5 / 40.8 / 55.6 / 0.0% / 0.0% / 82.4% | +38.9 / 135.7 / 219.9 / 0.0% / 0.0% / 58.8% | +3.6 / 89.8 / 115.0 / 5.9% / 0.0% / 81.2% | +58.8 / 143.3 / 227.6 / 47.1% / 0.0% / 77.8% |
| Cohort and F0 | men, 220-260 Hz | 1 | -9.8 / 9.8 / 9.8 / 0.0% / 0.0% / 100.0% | +122.8 / 122.8 / 122.8 / 0.0% / 0.0% / 0.0% | -31.9 / 31.9 / 31.9 / 0.0% / 0.0% / 100.0% | - / - / - / 100.0% / - / - |
| Cohort and F0 | women, <180 Hz | 30 | -11.1 / 29.5 / 38.8 / 0.0% / 0.0% / 93.3% | +10.5 / 107.8 / 163.6 / 0.0% / 0.0% / 70.0% | +22.3 / 78.6 / 124.2 / 6.7% / 0.0% / 96.4% | +50.8 / 189.1 / 376.3 / 23.3% / 0.0% / 78.3% |
| Cohort and F0 | women, 180-<220 Hz | 254 | -15.8 / 39.6 / 54.7 / 0.0% / 0.0% / 86.6% | +25.5 / 125.4 / 179.6 / 0.4% / 0.0% / 63.6% | +10.0 / 60.6 / 89.6 / 2.8% / 0.0% / 89.9% | +39.2 / 134.2 / 268.0 / 14.6% / 0.9% / 83.7% |
| Cohort and F0 | women, 220-260 Hz | 270 | -15.0 / 36.2 / 57.1 / 0.0% / 0.0% / 88.1% | +50.2 / 151.2 / 213.1 / 0.4% / 0.0% / 53.5% | +9.7 / 80.7 / 143.1 / 2.6% / 0.0% / 88.6% | +42.9 / 144.3 / 254.3 / 8.1% / 0.0% / 78.6% |
| Cohort and F0 | women, >260 Hz | 22 | -10.2 / 21.4 / 30.3 / 0.0% / 0.0% / 95.5% | +52.2 / 101.8 / 154.7 / 0.0% / 0.0% / 68.2% | +8.4 / 63.5 / 77.4 / 0.0% / 0.0% / 100.0% | +7.8 / 98.7 / 129.5 / 9.1% / 5.0% / 89.5% |
| Cohort and F0 | children, 180-<220 Hz | 151 | -20.7 / 43.4 / 70.2 / 0.0% / 0.0% / 82.8% | +34.0 / 141.1 / 195.0 / 2.0% / 0.0% / 58.8% | +36.1 / 109.4 / 183.4 / 4.6% / 0.0% / 78.5% | +60.0 / 150.3 / 263.0 / 16.6% / 1.6% / 77.4% |
| Cohort and F0 | children, 220-260 Hz | 307 | -21.6 / 40.8 / 60.3 / 0.0% / 0.0% / 85.0% | +24.6 / 138.4 / 214.9 / 0.7% / 0.0% / 54.8% | -1.0 / 117.8 / 226.9 / 3.3% / 0.0% / 80.5% | +31.7 / 161.2 / 311.6 / 14.7% / 0.8% / 79.6% |
| Cohort and F0 | children, >260 Hz | 94 | -8.9 / 33.5 / 58.1 / 0.0% / 0.0% / 90.4% | +37.9 / 145.7 / 207.2 / 3.2% / 0.0% / 60.4% | -2.3 / 93.9 / 197.3 / 0.0% / 0.0% / 88.3% | +19.9 / 154.8 / 294.2 / 11.7% / 1.2% / 79.3% |

## Saved F4 and broad-pole diagnostic

**Run** — `make bench-hillenbrand` (Hillenbrand vowels) on 2026-11-22 at `0e50424ba`.

| Cohort | Tokens | F4 labels | Compared | Median signed error (Hz) | Median abs. error (Hz) | B4 >600 Hz | F4-F3 <=400 Hz | F4 low | F5 matches | Median candidates | Window evaluable | Window matches | Candidates with window match |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| all | 1668 | 1425 | 1417 | +19.3 | 72.5 | 374 | 9 | 99 | 216 | 3 | 760 | 60 | 2 |
| men | 540 | 446 | 446 | +10.2 | 71.6 | 80 | 4 | 36 | 86 | 1 | 307 | 33 | 1 |
| women | 576 | 508 | 505 | +27.5 | 73.7 | 128 | 1 | 33 | 89 | 2 | 254 | 25 | 1 |
| children | 552 | 471 | 466 | +22.9 | 72.5 | 166 | 4 | 30 | 41 | 0 | 199 | 2 | 0 |
