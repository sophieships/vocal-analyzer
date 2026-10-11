# Resonance estimator contracts and calibration

Whole-recording dispersion is the Praat/Burg OLS slope over at least three
usable F1–F4 medians, with a VTL plausibility guard. History, comparisons,
reference bands, and benchmarks use it.
`has_formant_dispersion` is explicitly a whole-recording-only evidence signal;
per-vowel-only analysis supplies descriptive formants, not that dispersion.

The timeline's `timeline_burg_f1_f3_v1` is **F1–F3 spacing**, `(F3-F1)/2`,
requiring three finite ordered positive formants. It has no two-formant proxy
and no whole-recording reference/target bands, including in the A/B overlay.
For (400, 2000, 2800), both slopes are 1200 Hz; adding F4=3300 changes the
whole-recording slope to 950 Hz while the contour stays 1200 Hz.

Live `live_lpc_f1_f3_v1` is experimental **live F1–F3 spacing** from NumPy LPC,
30 ms frames, 20 ms hop, 5500 Hz ceiling, and median F1–F3. It must not inherit
offline population bands. When a practice record is saved with a live median,
the server (and the browser release's application layer) stamps this ID as its
`dispersion_estimator`; clients cannot set it. A record without it has an
unknown estimator.

## Live tolerance from frame-to-frame spread

The resonance exercise compares each live packet with a target on the live
estimator's own scale, so its tolerance comes from how far one packet's
dispersion moves from the take's median. `LIVE_RESONANCE_TOLERANCE_HZ` in
`exercises/library.py` is the 90th percentile of |packet dispersion − take
median| over 20 ms packets from the shipped `StreamingAnalyzer` path, rounded
up to the next 10 Hz:

| Fixtures | Takes | 90th-percentile deviation |
|---|---:|---:|
| Synthetic harmonic vowels (`vowel_like_harmonic`, F0 80–210 Hz, two formant sets, 16 kHz, 1 s) | 10 | 103.8 Hz |
| klattwerk sketches (F0 110/165/220 Hz, dispersion 950/1050/1150 Hz, /a i u/, 44.1 kHz, 1.5 s) | 27 | 117.2 Hz |

The tolerance is 120 Hz.
`tests/test_realtime/test_resonance.py::test_live_tolerance_covers_frame_spread_on_synthetic_vowels`
and `::test_live_tolerance_covers_frame_spread_on_klattwerk_vowels` repeat the
measurement and fail if either percentile exceeds the tolerance. Most takes
hold within a few hertz of their median; the tail comes from takes where the
LPC pick switches between two formant identifications, where single packets
sit up to 813 Hz (synthetic) and 606 Hz (klattwerk) from the median. The
fixtures are synthetic, so recorded speech may spread further.

The built-in resonance exercise still has `scoring_enabled=false` and returns
`uncalibrated_estimator`: its target anchor comes from offline whole-recording
dispersion, which differed from the live estimate by up to 543.7 Hz on the
same synthetic vowels when #553 measured it.

## Voicing and sample-rate bounds

Vowel segmentation derives pitch step from real voiced timestamps and their
original frame indices. Nearest-neighbour acceptance is bounded by half that
step, so an omitted pitch frame retains its own unvoiced cell. Both detected
and externally aligned vowel paths use this lookup.

Realtime pitch ranks genuine local peaks rather than search-edge flanks. A
stronger short-lag peak must exceed 0.8 autocorrelation before it vetoes an
in-range candidate as an above-ceiling period; weaker short-lag noise must not
veto breathy speech.

Below 16 kHz, timeline and word-formant extraction omit formants, matching the
analysis summary. Per-vowel analysis stores its selected Burg ceiling; word
extraction receives the prepared workspace ceiling even if no vowel survives.

The method versions these changes stamp are listed in
[measurement-methods.md](../design/measurement-methods.md). The live and timeline
estimator IDs are named separately from the offline fields and are not used for
history values.
