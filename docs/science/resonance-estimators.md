# Resonance estimator contracts and calibration

Whole-recording dispersion remains the historical Praat/Burg OLS slope over
at least three usable F1–F4 medians, with the existing VTL plausibility guard.
History, comparisons, reference bands, and benchmarks continue to use it.
`has_formant_dispersion` is explicitly a whole-recording-only evidence signal;
per-vowel-only analysis supplies descriptive formants, not that dispersion.

The timeline's `timeline_burg_f1_f3_v1` is **F1–F3 spacing**, `(F3-F1)/2`,
requiring three finite ordered positive formants. It has no two-formant proxy
and no whole-recording reference/target bands, including in the A/B overlay.
For (400, 2000, 2800), both slopes are 1200 Hz; adding F4=3300 changes the
whole-recording slope to 950 Hz while the contour stays 1200 Hz.

Live `live_lpc_f1_f3_v1` is experimental **live F1–F3 spacing** from NumPy LPC,
30 ms frames, 20 ms hop, 5500 Hz ceiling, and median F1–F3. It must not inherit
offline population bands. The companion practice PR stores this estimator ID
alongside each live median; absent IDs on old records remain unknown.

## Reproducible synthetic calibration

`tests/test_realtime/test_resonance.py::test_offline_live_calibration_bound`
runs both estimators on ten deterministic one-second, 16 kHz harmonic vowels
from `tests.helpers.streaming_audio.vowel_like_harmonic`, with its default
180 Hz bandwidth and 0.5 amplitude. Offline uses adaptive pitch and selected
Burg ceiling; live uses the shipped frame and hop settings. Rows give
live-minus-offline dispersion, in Hz:

| F0 Hz | Formants 400,2000,2800,3300 | Formants 350,900,2200,3200 |
|---:|---:|---:|
| 80 | 524.7 | 178.5 |
| 95 | 513.2 | 17.2 |
| 130 | 517.8 | 457.0 |
| 180 | 506.5 | 453.1 |
| 210 | 511.6 | 457.1 |

The measured range is +17.2 to +524.7 Hz; median +481.8 Hz. The old 90 Hz
tolerance is unsupported. The diagnostic envelope rounds the maximum up to
550 Hz, but **does not award adherence**: the built-in resonance exercise has
`scoring_enabled=false`, and returns `uncalibrated_estimator` with no observed
scoring value. A broad envelope would make success misleading. Users may
still observe the live contour. Enabling scoring requires same-estimator
personal calibration and validation on recorded speech; these synthetic
fixtures establish a regression bound, not a population calibration.

## Voicing and sample-rate bounds

Vowel segmentation derives pitch step from real voiced timestamps and their
original frame indices. Nearest-neighbour acceptance is bounded by half that
step, so an omitted pitch frame retains its own unvoiced cell. Both detected
and externally aligned vowel paths use this lookup.

Realtime pitch ranks genuine local peaks, not search-edge flanks. Confidence
corrects Hann-window overlap attenuation, keeping low-F0 30 ms frames from
failing solely because they contain fewer periods. A stronger short-lag peak
must exceed 0.8 autocorrelation before it vetoes an in-range candidate as an
above-ceiling period; weaker short-lag noise must not veto breathy speech.

Below 16 kHz, timeline and word-formant extraction omit formants, matching the
analysis summary. Per-vowel analysis stores its selected Burg ceiling; word
extraction receives the prepared workspace ceiling even if no vowel survives.

Per-vowel aggregate F1–F3 and coverage evidence use method version 2 because
real-grid voicing changes segment selection. Top-level F1–F3 aliases carry
version 2 only when they expose the per-vowel aggregate. Whole-recording F1–F4,
dispersion, and VTL retain method 1. The separately named live and timeline
estimator IDs start at version 1; neither replaces offline history values.
