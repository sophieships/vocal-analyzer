# PTDB-TUG expansion study

`make bench-ptdb-expansion` scores the analyzer pitch track on 400 PTDB-TUG rows, 20 prompts from
each of the 20 speakers (10 women, 10 men), and screens the laryngograph-derived REF track against
a second F0 estimate from the raw EGG. It is a study, not a suite: it gates nothing, and
the 24-row `gold-standard` anchor and its thresholds are unchanged.

- **Rows** (`benchmarks/validation/ptdb_tug_rows.py`): `sa1`, `sa2`, the speaker's gold-standard
  rows, and prompts spread evenly over the rest of the speaker's live REF listing. The two TSVs pin
  each REF file's SHA-256 and size. Each row downloads its MIC WAV, REF `.f0` and LAR EGG WAV
  through the gold-standard PTDB-TUG adapter, about 1.4 MB per row (553 MB raw and 193 MB
  normalized for 400 rows, measured). Rebuild the TSVs with
  `uv run python -m benchmarks.validation.ptdb_tug_rows` after changing the rule.
- **Scoring**: the same 16 kHz normalized audio, analyzer track, center-trim alignment and frame
  metrics as the gold-standard rows (`ptdb_tug.aligned_reference_frames`,
  `pitch_frame_metrics.pitch_reference_metrics`).
- **EGG reference** (`benchmarks/validation/egg_f0.py`, method `egg_f0_degg_praat_agreement_v2`):
  the EGG is band-passed 20 Hz to 1.5 kHz (4th-order zero-phase Butterworth); cycle F0 comes from
  dEGG closure peaks and from Praat autocorrelation on the band-passed EGG, 50 to 1200 Hz. A frame
  is reference where both agree within 50 cents; otherwise it is ambiguous. It is read at each REF
  frame's center, 16 ms after the frame start (half the 32 ms RAPT window).
- **Screen**: a REF-voiced frame is masked when the EGG reference is voiced and differs from REF
  by more than 20 %. Masked frames leave both tracks; ambiguous or EGG-unvoiced frames stay.
- **Thresholds**: each gold-standard per-row threshold is re-derived as the per-row quantile that
  95 % of rows meet (the 5 % quantile for `vuv_agreement`). Intervals come from 2,000 speaker
  bootstrap draws that resample the 10 women and the 10 men separately. The speaker-disjoint check
  derives the threshold on the odd-numbered speakers and reports the share of the even-numbered
  speakers' rows that meet it, and the reverse.
- **REF extraction** as the adapter records it (`ptdb_tug.REFERENCE_EXTRACTION`): Kaiser high-pass
  (25 Hz women, 15 Hz men), then RAPT with a 32 ms window and 10 ms hop. The adapter assumes the
  2011 report's Kaiser β of 0.5; the 2024 re-extraction paper prints 5.
- `--frames <run>/frames.npz` rebuilds the report without rescoring. Results go to
  `benchmarks/.artifacts/ptdb-expansion/<timestamp>-<shortsha>/{frames.npz,report.json,report.md}`.

## Findings (one run, macOS arm64, 8 Nov 2026)

- The 24 gold-standard rows recomputed inside the study match the blessed
  `gold-standard-v0.9-16khz` frame metrics exactly (largest difference 0 on every metric).
- Screening masks 177 of 69,407 REF-voiced frames (0.26 %). It takes pooled gross pitch error from
  2.60 % to 2.43 % and octave error from 2.03 % to 1.87 %, so about one in fifteen of the gross
  errors scored against REF are REF frames the EGG contradicts. Masked frames have a lower mean REF
  peak correlation (0.68) than kept adjudicated frames (0.92); the REF voicing probability is 1 on
  both.
- Masking is concentrated in women: F06 1.6 %, F01 and F10 0.7 %, every man 0.3 % or less.
- Gross errors are concentrated in three women. F06, F08 and F10 have pooled gross error of 12.4 %,
  10.1 % and 11.1 % (screened 11.8 %, 9.9 %, 10.8 %); every other speaker is under 4 %. All three
  are even-numbered, so thresholds derived on the odd speakers pass only 79 % of even-speaker rows
  for gross error and 81.5 % for octave error.
- By REF F0, gross error is highest below 180 Hz (4.0 %, 3.8 % screened) and 0.4 % to 1.4 % above
  it. Fine MAE rises with F0, from 2.8 Hz below 180 Hz to 7.8 Hz at 300 Hz and above.
- PTDB-TUG thins out above 250 Hz: 1,550 REF frames from 9 speakers in 250 to 300 Hz and 228
  frames from 6 speakers at 300 Hz and above. It cannot carry a high-F0 claim on its own.
- Every re-derived threshold is tighter than the current gate, and every current gate is met by
  97.5 % of rows or more. The derived values are reference values only; the gold-standard gates
  stay as they are. The tables below give the intervals.

## Tables

### Unscreened frames

**Run** — `benchmarks.ptdb_expansion` (PTDB-TUG) on 2026-11-08 at recorded revision `0cc52a52c`. Published in `6a922c5e`.

| metric | pooled |
|---|---|
| frame_count | 291181 |
| reference_voiced_frames | 69407 |
| estimated_voiced_frames | 68642 |
| mutually_voiced_frames | 59393 |
| vuv_agreement | 0.9338 |
| missing_rate | 0.1443 |
| false_voiced_rate | 0.0417 |
| gross_pitch_error_rate | 0.02596 |
| octave_error_rate | 0.02025 |
| fine_pitch_bias_hz | -0.8024 |
| fine_pitch_abs_bias_hz | 0.8024 |
| fine_pitch_mae_hz | 3.354 |
| fine_pitch_rmse_hz | 5.145 |

**Run** — `benchmarks.ptdb_expansion` (PTDB-TUG) on 2026-11-08 at recorded revision `0cc52a52c`. Published in `6a922c5e`.

| REF F0 band (Hz) | frames | speakers | missing_rate | gross_pitch_error_rate | octave_error_rate | fine_pitch_mae_hz | fine_pitch_bias_hz |
|---|---|---|---|---|---|---|---|
| <180 | 43663 | 20 | 0.1844 | 0.04035 | 0.03198 | 2.815 | -0.5027 |
| 180-220 | 19142 | 15 | 0.07857 | 0.003629 | 0.002154 | 3.687 | -1.319 |
| 220-250 | 4824 | 11 | 0.06323 | 0.004204 | 0.002434 | 4.78 | -1.001 |
| 250-300 | 1550 | 9 | 0.08516 | 0.0141 | 0.009168 | 7.092 | -0.9487 |
| >=300 | 228 | 6 | 0.09211 | 0.009662 | 0.009662 | 7.81 | -1.16 |

**Run** — `benchmarks.ptdb_expansion` (PTDB-TUG) on 2026-11-08 at recorded revision `0cc52a52c`. Published in `6a922c5e`.

| threshold | current | rows passing | derived | 95 % interval | held out odd to even | even to odd |
|---|---|---|---|---|---|---|
| vuv_agreement (min) | 0.83 | 97.5% | 0.879 | 0.8298 to 0.9035 | 89.5% | 97.5% |
| gross_pitch_error_rate (max) | 0.32 | 99.2% | 0.1586 | 0.06 to 0.2097 | 79.0% | 99.5% |
| fine_pitch_mae_hz (max) | 8 | 99.8% | 5.316 | 4.888 to 5.652 | 94.5% | 95.5% |
| fine_pitch_rmse_hz (max) | 10 | 99.2% | 7.982 | 7.153 to 8.504 | 92.5% | 96.5% |
| fine_pitch_abs_bias_hz (max) | 5 | 100.0% | 2.674 | 1.931 to 3.237 | 91.5% | 97.0% |
| octave_error_rate (max) | 0.32 | 99.5% | 0.1362 | 0.0414 to 0.192 | 81.5% | 99.5% |
| missing_rate (max) | 0.55 | 99.2% | 0.3145 | 0.2544 to 0.4571 | 91.5% | 98.0% |
| false_voiced_rate (max) | 0.15 | 99.2% | 0.0942 | 0.0759 to 0.1145 | 91.5% | 96.5% |

### Screened frames

**Run** — `benchmarks.ptdb_expansion` (PTDB-TUG) on 2026-11-08 at recorded revision `0cc52a52c`. Published in `6a922c5e`.

| metric | pooled |
|---|---|
| frame_count | 291004 |
| reference_voiced_frames | 69230 |
| estimated_voiced_frames | 68496 |
| mutually_voiced_frames | 59247 |
| vuv_agreement | 0.9339 |
| missing_rate | 0.1442 |
| false_voiced_rate | 0.0417 |
| gross_pitch_error_rate | 0.02425 |
| octave_error_rate | 0.01868 |
| fine_pitch_bias_hz | -0.8036 |
| fine_pitch_abs_bias_hz | 0.8036 |
| fine_pitch_mae_hz | 3.352 |
| fine_pitch_rmse_hz | 5.141 |

**Run** — `benchmarks.ptdb_expansion` (PTDB-TUG) on 2026-11-08 at recorded revision `0cc52a52c`. Published in `6a922c5e`.

| REF F0 band (Hz) | frames | speakers | missing_rate | gross_pitch_error_rate | octave_error_rate | fine_pitch_mae_hz | fine_pitch_bias_hz |
|---|---|---|---|---|---|---|---|
| <180 | 43503 | 20 | 0.1844 | 0.03754 | 0.0294 | 2.814 | -0.5043 |
| 180-220 | 19131 | 15 | 0.07862 | 0.003631 | 0.002156 | 3.684 | -1.319 |
| 220-250 | 4819 | 11 | 0.06288 | 0.004207 | 0.002436 | 4.773 | -1.001 |
| 250-300 | 1549 | 9 | 0.08457 | 0.0141 | 0.009168 | 7.092 | -0.9487 |
| >=300 | 228 | 6 | 0.09211 | 0.009662 | 0.009662 | 7.81 | -1.16 |

**Run** — `benchmarks.ptdb_expansion` (PTDB-TUG) on 2026-11-08 at recorded revision `0cc52a52c`. Published in `6a922c5e`.

| threshold | current | rows passing | derived | 95 % interval | held out odd to even | even to odd |
|---|---|---|---|---|---|---|
| vuv_agreement (min) | 0.83 | 97.8% | 0.879 | 0.8305 to 0.9035 | 89.5% | 97.5% |
| gross_pitch_error_rate (max) | 0.32 | 99.2% | 0.1425 | 0.0575 to 0.2006 | 80.0% | 100.0% |
| fine_pitch_mae_hz (max) | 8 | 99.8% | 5.316 | 4.888 to 5.652 | 94.5% | 95.5% |
| fine_pitch_rmse_hz (max) | 10 | 99.2% | 7.982 | 7.153 to 8.504 | 92.5% | 96.5% |
| fine_pitch_abs_bias_hz (max) | 5 | 100.0% | 2.735 | 1.931 to 3.237 | 91.5% | 97.0% |
| octave_error_rate (max) | 0.32 | 99.5% | 0.1289 | 0.0377 to 0.1798 | 82.5% | 100.0% |
| missing_rate (max) | 0.55 | 99.2% | 0.3135 | 0.2545 to 0.4571 | 91.5% | 98.0% |
| false_voiced_rate (max) | 0.15 | 99.2% | 0.0942 | 0.0759 to 0.1145 | 91.5% | 96.5% |

### Screening by speaker

**Run** — `benchmarks.ptdb_expansion` (PTDB-TUG) on 2026-11-08 at recorded revision `0cc52a52c`. Published in `6a922c5e`.

| speaker | rows | REF voiced | EGG adjudicated | EGG unvoiced | masked | mask rate | of adjudicated |
|---|---|---|---|---|---|---|---|
| F01 | 20 | 3466 | 2912 | 33 | 24 | 0.7% | 0.8% |
| F02 | 20 | 2921 | 2575 | 11 | 14 | 0.5% | 0.5% |
| F03 | 20 | 4416 | 3938 | 11 | 9 | 0.2% | 0.2% |
| F04 | 20 | 3303 | 2691 | 342 | 6 | 0.2% | 0.2% |
| F05 | 20 | 4211 | 3395 | 121 | 2 | 0.0% | 0.1% |
| F06 | 20 | 3639 | 2845 | 24 | 57 | 1.6% | 2.0% |
| F07 | 20 | 3234 | 2941 | 25 | 5 | 0.2% | 0.2% |
| F08 | 20 | 3507 | 2383 | 691 | 9 | 0.3% | 0.4% |
| F09 | 20 | 4119 | 3903 | 0 | 13 | 0.3% | 0.3% |
| F10 | 20 | 2706 | 1718 | 8 | 20 | 0.7% | 1.2% |
| M01 | 20 | 3357 | 2872 | 16 | 0 | 0.0% | 0.0% |
| M02 | 20 | 2988 | 2166 | 270 | 0 | 0.0% | 0.0% |
| M03 | 20 | 3794 | 3440 | 14 | 0 | 0.0% | 0.0% |
| M04 | 20 | 3605 | 3159 | 52 | 0 | 0.0% | 0.0% |
| M05 | 20 | 3594 | 3178 | 27 | 2 | 0.1% | 0.1% |
| M06 | 20 | 4242 | 3762 | 26 | 3 | 0.1% | 0.1% |
| M07 | 20 | 3492 | 2427 | 641 | 0 | 0.0% | 0.0% |
| M08 | 20 | 2803 | 2395 | 9 | 4 | 0.1% | 0.2% |
| M09 | 20 | 2847 | 2500 | 24 | 8 | 0.3% | 0.3% |
| M10 | 20 | 3163 | 2914 | 16 | 1 | 0.0% | 0.0% |

### REF auxiliary columns

**Run** — `benchmarks.ptdb_expansion` (PTDB-TUG) on 2026-11-08 at recorded revision `0cc52a52c`. Published in `6a922c5e`.

| REF-voiced frames | count | voicing probability | peak correlation |
|---|---|---|---|
| masked | 177 | 1 | 0.6769 |
| kept_adjudicated | 57937 | 1 | 0.9163 |

### Gold-standard rows against the blessed baseline

Baseline `gold-standard-v0.9-16khz`, 24 rows; largest absolute difference per metric: estimated_voiced_frames 0, false_voiced_rate 0, fine_pitch_abs_bias_hz 0, fine_pitch_bias_hz 0, fine_pitch_mae_hz 0, fine_pitch_rmse_hz 0, frame_count 0, gross_pitch_error_rate 0, missing_rate 0, mutually_voiced_frames 0, octave_error_rate 0, reference_voiced_frames 0, vuv_agreement 0.
