# Method changes that affect evidence

Measurement-method changes that move stored numbers or a model's evidence tier.
The evidence tiers themselves are in [validation.md](validation.md).

## Saved pitch confidence

New analyses grade pitch confidence from two recording warnings, low
signal-to-noise ratio (`low_snr`) and clipping (`clipping_detected`). With
neither warning, confidence is high. One warning gives moderate confidence
and both give low confidence. The grade describes recording conditions.
It does not estimate the probability of a pitch error.

Recordings labels low-confidence pitch readings. Compare keeps both values
and omits the pitch delta if either reading has low confidence. Progress
shows each low-confidence reading as an isolated dot.

Earlier reports retain their stored high confidence until reanalysis. The
pitch estimator and method version are unchanged. See [ADR 0013](adr/0013-one-method-version-per-estimator.md).

## Comparing saved resonance scale readings

The [repeatability run](../benchmarks/RESONANCE_SCALE.md#result) on the Rust engine
returned 813 scale readings from 840 samples. For long readings the estimated
threshold rose from 2.6 to 3.21 log percent. Compare now calls a 3% difference
steady when both recordings have at least 32.31 seconds of usable voiced speech
and compatible recording setups and methods. This changes the interpretation of
saved measurements. The stored estimates use the same method versions.

## Offline pitch level gates

The offline pitch tracker scales its silence and rumble gates with the
loudest frame of the recording. Before, both were fixed, so a quieter copy
of a take could lose voiced frames. Four public clips kept every voiced
frame and pitch value at their original level. The PVQD and ARCTIC
comparisons have not been run with this change, and the `pitch.*` method
versions are unchanged until they are.

## Saved audio resampling

The clean-room Rust resampler downsamples saved audio above 16 kHz.
Small differences in the rolloff near 8 kHz can shift the sibilant center
of gravity. They can also move voicing boundaries, changing which frames
contribute to pitch and formant measurements. The Rust least-squares fit
for formant dispersion can round a tie differently by 0.1 Hz.

Each comparison started with an empty normalized-audio cache and covered
all 296 PVQD recordings. The table gives maximum absolute differences from
`pvqd-pilot-v0.7-rust` with the formant-ceiling corridor off and
`pvqd-pilot-corridor-on-v4-rust` with it on. Each maximum uses the
recordings with a measurement for that metric. Both comparisons had zero
failures and zero warnings. Method versions are unchanged.

| Measurement | Corridor off | Corridor on |
| --- | ---: | ---: |
| Mean pitch (Hz) | 0.3 | 0.3 |
| Median pitch (Hz) | 0 | 0 |
| Pitch range (Hz) | 2.3 | 2.3 |
| Pitch standard deviation (Hz) | 0.1 | 0.1 |
| Pitch expressiveness (semitones) | 0.02 | 0.02 |
| Voiced frames (percentage points) | 0.1 | 0.1 |
| Whole-recording F1, F2, F3, F4 medians (Hz) | 0.9, 1.9, 1.4, 4.8 | 0.9, 1.1, 0.5, 0.1 |
| Formant dispersion (Hz) | 1.1 | 0.4 |
| Apparent tract length (cm) | 0.01 | 0.01 |
| Per-vowel aggregate F1, F2, F3 (Hz) | 0.1, 0.2, 0.1 | 0.3, 1.1, 0.4 |
| Mean intensity (dB) | 0.34 | 0.34 |
| Corrected H1\*−H2\* and H1\*−A3\* (dB) | 0.04, 0.07 | 0.05, 0.03 |
| CPPS (dB) | 0.01 | 0.01 |
| Jitter and shimmer (percentage points) | 0.052, 0.138 | 0.052, 0.138 |
| Sibilant center of gravity and spread (Hz) | 0.6, 1.1 | 0.6, 1.1 |
| Sibilant skewness and kurtosis | 0.005, 0.078 | 0.005, 0.078 |

## Other method changes

- The [saved Rust estimators](design/measurement-methods.md) replace Praat
  acoustic extraction. Burg uses a Kaiser-windowed FIR resampler and a 10 ms
  frame grid. Pole assignments can move the corridor winner, corrected
  harmonics, coherence and whole-recording or per-vowel medians. Dispersion
  still fits the whole-recording medians. Shimmer now uses interpolated
  peak-to-peak amplitudes in pulse-centered windows. Jitter uses the decoded
  pitch contour. CPPS, HNR, intensity, LTAS and its bandwidth estimate
  also receive new stamps. Sibilants, raw H1–H2, spectral tilt and resonance
  scale retain their versions. Existing reports keep their original stamps.
- [PVQD v4](validation-perceptual-models.md) restores predictions for the
  default saved methods. Its held-out macro MAE rose from 11.06 to 11.27.
  Only breathiness had lower held-out error. The training cohort includes
  two recordings without voiced frames and six reduced-order retries.
- Saved pitch uses the [probabilistic tracker](../benchmarks/validation/PROB_PITCH.md).
  Median, spread and voiced-frame selection use the Viterbi path. Pitch and
  expressiveness are method 2 and percentile range is method 3. PVQD v3
  required Praat pitch and declined these inputs.

- Pitch range (`pitch.range`, method 2) is the 95th minus the 5th percentile of
  voiced F0, with linear interpolation between sorted frames. A single frame can
  set either endpoint of the old minimum-to-maximum span. On the PVQD pilot
  recording `pvqd-la5003-enss`, a 0.1 Hz difference in the adaptive Praat floor
  moved the frame grid and shifted that span from 211.8 Hz on macOS arm64 to
  223.0 Hz on Linux x86_64. The percentile spans are 107.1 and 107.6 Hz,
  respectively, a 0.47% difference relative to macOS and within the 5%
  tolerance. Formant dispersion is 1176.8 and 1173.9 Hz, respectively.
  Compare flags saved readings made with different range methods. The shipped
  PVQD model's range feature still spans the pitch extrema. It now derives the
  span from the saved endpoints, which can shift the feature by one 0.1 Hz
  rounding step.

- A plausible five-formant ceiling-search winner with a median F4 bandwidth above 900 Hz
  and a median F5 bandwidth of at most 600 Hz, whose F4 sits within 850 Hz of F3
  or has a median bandwidth of at least 1,100 Hz, is refit with four formants at
  the same ceiling. The analyzer takes only F4 from the refit, and only
  when the refit keeps F1-F3 within the identity limit, puts F4 above F3 and narrows
  F4; F1-F3,
  per-vowel formants, voice quality and the timeline stay on the five-formant
  fit. The refit changes the search estimator, so every analysis with the search
  stamps F4 version 4 and dispersion and apparent tract length version 5 (ADR 0013); whether a
  recording's F4 came from the refit is recorded as `formants.f4_refit_adopted`.
  On the Hillenbrand /hVd/ vowels (one full run of `make bench-hillenbrand`) the
  refit was adopted on 52 of 1,668 tokens, including 27 of the 29 tokens the
  saved-F4 diagnostic marks as a broad pole in the F4 slot. Their median absolute
  F4 error fell from 637.2 Hz to 73.4 Hz. Saved F4 mean absolute error fell from
  162.1 Hz to 150.7 Hz (children 167.0 Hz to 157.2 Hz) and F4 within tolerance
  rose from 77.9% to 79.5%. F1-F3 are unchanged on every token. On the 1,388
  labeled tokens that are not candidates, F4 mean absolute error stayed at
  151.7 Hz. The refit also changed 25 tokens that are not candidates: 15 of them
  are in that labeled set, with F4 error lower on 7 and higher on 8, and the
  other 10 have no F4 label. The two separator limits were chosen on this corpus, so these figures
  are in-sample. On synthetic klattwerk renders with a configured F4, median absolute F4 error
  fell from 850 Hz to 38 Hz on 24 S1 renders (F4 changed on 18) and from 388 Hz to 31 Hz on
  36 H1 renders (F4 changed on 25); the diagnosis of the low saved F4 came from the S1 renders, so they
  are not held out either. The held-out check is the tube-model corpus
  (`make bench-tube-truth`, another synthesizer, used for neither the diagnosis nor the
  limits; one run before and one after on macOS arm64). There the refit changed F4 on 5 of
  the 585 static vowels with a saved F4 and on none of the 160 sentences. All 5 moved toward
  the tract's true F4: their median absolute error fell from 537.8 Hz to 81.9 Hz, and 2 of
  them (/u/ on a 12.5 cm tract, true F4 near 6 kHz) are still about 2.5 kHz low. F1-F3 and
  the selected ceiling are unchanged on all 760 renders. No cached corpus of recorded speech
  outside Hillenbrand has F4 labels, so the result on recorded voices is in-sample only.
  On the 296 rated PVQD recordings the refit was adopted on none and every measurement
  equals the run without it, so the PVQD model's coefficients are unchanged and only its
  pinned dispersion and apparent tract length versions move. A prediction for a recording whose F4 came from
  the refit gets the experimental tier, because no rated recording was measured that way.
- On the SpAA-LAB sustained female /e/, the adopted four-formant refit changed
  the saved F4 from 3,382 Hz to 3,947 Hz, dispersion from 890.6 Hz to 1,060.1 Hz
  and apparent tract length from 19.65 cm to 16.51 cm; F3 stays at 2,868 Hz. An
  independent cepstral envelope placed F4 at 3,866 Hz and autocorrelation LPC
  placed it at 3,912 Hz, so the earlier estimate fell in the trough between F3
  and F4. The corridor-on sustained-vowel baseline is re-blessed for this row;
  the other nine SpAA vowels move by at most one rounding step.
- Corrected H1-H2 and H1-A3 use the DC-normalized conjugate-pole response of Iseli,
  Shue & Alwan (2007), Eq. 1 (DOI 10.1121/1.2697522), at the 16 kHz preprocessing
  rate. Tests check it against an independent polynomial transfer function
  at 16, 22.05, 44.1 and 48 kHz; that validates the correction arithmetic, not the
  formant estimates it uses.
- **PVQD `pvqd-perception-v2` (historical, superseded by `v3`):** Retrained on
  method-2 features (`perception-feature-vector-v2`, dropping residual H1\*)
  from `pvqd-pilot` with the formant-ceiling search enabled (the default; `v1`
  had it off). The artifact pinned 10 measurement method versions and refused
  mismatched versions (`incompatible_model`), so corridor-off analyses received
  no rating. On the grouped held-out split (296 files, 60 test, seed 0), macro
  MAE fell from 11.515 to 11.181 and macro R² rose from 0.483 to 0.521
  (severity 13.634 → 13.673, roughness 9.157 → 8.711, breathiness
  12.074 → 11.941, strain 11.194 → 10.401). The 30 dB SNR refusal threshold was
  unchanged.
- **Reduced-order formant retry (pre-ADR-0013 behavior vs. current rule):**
  Under `pvqd-perception-v2`, the reduced-order formant retry stamped separate
  method versions (`3` for corrected H1-H2, H1-A3, dispersion, and VTL; `6` for
  per-vowel aggregate F1-F3; `4` for per-vowel evidence), listed in
  `experimental_method_versions` so matching results received `experimental`
  status. Those earlier measurements (0 of 505 speech/control analyses and 0 of
  296 PVQD files; 44 of 96 synthetic klattwerk anchors) used an earlier trigger
  requiring every plausible coarse fit to have F2 or F3 median bandwidth > 600 Hz.
  The current trigger runs the retry whenever the original order's coarse winner
  has any F1–F3 median bandwidth > 600 Hz, and since [ADR 0013](adr/0013-one-method-version-per-estimator.md)
  the retry no longer alters method versions—it records
  `formants.reduced_order_search_ran` as a diagnostic instead, while still
  tagging affected PVQD predictions as `experimental`.
- The earlier `pvqd-perception-v3` was trained on the 16 kHz features production
  computes; v2 was trained on 44.1 kHz features. The feature vector
  (`perception-feature-vector-v3`) enters two counts as rates per second of
  recording: `whole_voiced_frames_per_second` and
  `per_vowel_segments_per_second` replace the voiced-frame and vowel-segment
  counts. PVQD recordings last 4–71 s. On three app takes of 4–6 minutes the
  raw counts were 2 to 5.5 times the training maximum, and v2 predicted 100 for
  11 of their 12 ratings; v3 predicts severity 36–64 on the same takes. The 5 rated recordings the reduced-order retry measured
  (LA9004, NYU1025, PT033, PT060, SJ4006) are in the training set and listed in
  the report; the retry stamps stay experimental. On the same grouped held-out
  split as v2 (296 files, 60 test files, seed 0, one deterministic fit), macro
  MAE fell from 11.181 to 11.063 and macro R² rose from 0.521 to 0.535.
  Per-target MAE: severity 13.673 to 13.127, roughness 8.711 to 8.734,
  breathiness 11.941 to 12.063, strain 10.401 to 10.327. Five-fold grouped
  cross-validation over all 296 files moved the other way, macro MAE 10.669 to
  10.913 and R² 0.552 to 0.532; a refit with the raw counts on the same 16 kHz
  features gives 10.890 and 0.533, so most of that change comes from the
  16 kHz features. The `pvqd-pilot` corridor-on leg compares the predictions
  with a 5-point tolerance per rating.
- From 22 Nov 2026 a method version names the estimator and its settings, never the
  branch one recording took through it (ADR 0013). Every analysis with the corridor
  ceiling search stamps one set of new versions, whether or not the surplus-pole retry
  ran (`docs/design/measurement-methods.md`, Corridor ceiling search). The retry and
  the heuristic fallback are recorded on the formant result as
  `reduced_order_search_ran` and `ceiling_search_ran`. The PVQD artifact pins the new
  versions and refuses every other; its report lists the retry recordings from
  `reduced_order_search_ran`, and a prediction for a recording whose formant result
  records the retry stays experimental. Stored reports keep their earlier stamps.
- The formant-ceiling search fix changed method versions for corridor-on
  formants (`docs/design/measurement-methods.md`). Its baseline is
  `sustained-vowel-corridor-on-v1`; the evidence for that bless is in
  `benchmarks/baselines/deltas/sustained-vowel-corridor-on-v1-bless.md`.
- The clipping fraction checks the lower rail of a recording whose samples are all
  positive, and the upper rail of one whose samples are all negative. Before,
  each rail was clamped to zero and a rail at zero was skipped, so a recording clipped
  on one rail under a DC offset that kept every sample on one side of zero read 0: a
  200 Hz cosine at 48 kHz, 0.4 + 0.275 cos floored at 0.25, read 0 and reads 0.3125. A
  rail at exactly zero is still skipped, so a non-negative recording whose minimum is
  a run of digital silence reads as before. Only recordings with no sample on one side
  of zero can change. Like the high-rate crest change below, the fraction has no method version;
  it sets the clipping warning and the `clipped` evidence flag. No corpus was rerun for
  this change.
- The clipping fraction (`engine/quality.py:estimate_clipping_fraction`) counts a
  run of samples at the rail only when it lasts at least 40 microseconds and at
  least 2 samples: 2 samples up to 50 kHz, 4 at 88.2 and 96 kHz, 8 at 176.4
  and 192 kHz. Before, 2 samples counted at every rate, so the crest of a clean
  low-pitched sine at 96 or 192 kHz read as clipping. The rail tolerance is
  unchanged. The fraction is not serialized and has no method version, but it sets
  the clipping warning and the `clipped` evidence flag, and that flag withholds the
  PVQD rating (`low_signal_quality`). The 40 microseconds were chosen on constructed
  signals and then checked on new ones and on 96 public speech recordings
  (RAVDESS, CMU ARCTIC, VCTK, Palette), clipped at 1%, 5% and 10% of samples
  (rows of 2 s signals or whole recordings):
  - At 50 kHz and below every value is unchanged (3,240 of 3,240 rows).
  - At 88.2 to 192 kHz, clean sines that warn fell from 145 to 28 of 288. The 28
    are all 16-bit, low-pitched (55 or 82 Hz) or quiet (peak 0.01), with a crest
    that stays on one code for at least 4 or 8 samples. Sines whose crest falls
    midway between two samples fell from 16 to 0 of 16, and sines with vibrato
    from 6 to 0 of 16. The clean 110 Hz sine at 192 kHz that showed the fault, one
    of the signals the 40 microseconds were chosen on, read 0.002812 and reads 0.
  - Clean speech warns on 0 of 864 rows under either rule. Clipped speech warns
    on all 2,592 rows stored as float, 24-bit or 16-bit, and on all 864 rows
    with noise within 0.0005% of the peak added after the clip.
  - Loss: clipped speech dithered to 16 bits (TPDF) at 96 and 192 kHz warns on
    192 of 576 rows, against 576 before: all 192 are at 96 kHz, and none of the
    288 at 192 kHz warn. Dither breaks a plateau below full scale into runs
    shorter than 4 or 8 samples; the old rule caught pairs of the top dithered
    code. With 24-bit dither it warns on 576 of 576. Without the warning the
    PVQD model rates these recordings. Constructed signals clipped at full scale
    with 16-bit dither still warn (16 of 16 at 88.2 to 192 kHz), because the
    dither is clipped at the code range.
  - Loss: mild hard clipping at a high rate. In a separate synthetic check, a
    clipped 200 Hz cosine with 3-sample plateaus at 96 kHz or 7-sample plateaus
    at 192 kHz reads 0, against 0.0125 and 0.014583 before.
  - Clipping followed by resampling warns on 0 of 888 rows under either rule.
  - Over the 7,712 rows scored (resampled rows excluded), the warning is wrong
    on 463, against 218 before.
