# Resonance estimator contracts and calibration

Whole-recording dispersion is the Praat/Burg OLS slope over at least three
usable F1–F4 medians, with a plausibility guard on apparent tract length.
History, comparisons, reference bands, and benchmarks use whole-recording
dispersion.
`has_formant_dispersion` is explicitly a whole-recording-only evidence signal;
per-vowel-only analysis supplies descriptive formants, not that dispersion.

The timeline's `timeline_burg_f1_f3_v1` is **F1–F3 spacing**, `(F3-F1)/2`,
requiring three finite ordered positive formants. It has no two-formant proxy
and no whole-recording reference/target bands, including in the A/B overlay.
For (400, 2000, 2800), both slopes are 1200 Hz; adding F4=3300 changes the
whole-recording slope to 950 Hz while the contour stays 1200 Hz. Surfaces label
it "Resonance (F1–F3)".

`summaries/timeline_resonance.py` is its only implementation. A report gains the
field `resonance_f1_f3` when it is presented (both adapters, and the pipeline's
report for the in-flight job view), computed from the stored
`report.timeline.formant_tracks`, so reports saved before the field existed gain
it without re-analysis:

- `series`: one `[time, value or null]` pair per stored row, by the row rule
  above. The timeline and Compare draw it with their moving median, gap
  bridging and decimation.
- `summary`, estimator `timeline_burg_f1_f3_median_v1`: the median of the usable
  row values before any smoothing (the mean of the two middle values for an even
  count). Support is usable rows times the frame step, stated to the
  millisecond. Stored times are rounded to 0.1 ms, so the step is recovered from
  the grid: each consecutive time difference counts as the whole number of
  median differences it is closest to, and the step is the span divided by that
  count. The summary is unavailable, with `unavailable_reason`, when the tracks
  are missing (`no_tracks`), malformed (`malformed_tracks`: a row that is not
  four entries, a non-numeric value, or times that do not increase) or support
  is below 0.5 s (`short_support`). The 0.5 s minimum guards against near-empty
  summaries and has no accuracy evidence behind it.

The summary is descriptive. It is not D4, it does not feed history,
benchmarks, bands or scores, and it moves no stored number, so it carries no
method version.

Live `live_lpc_f1_f3_v1` is experimental **live F1–F3 spacing** from LPC,
30 ms frames, 20 ms hop, 5500 Hz ceiling, and median F1–F3. It must not inherit
offline population bands. When a practice record is saved with a live median,
the server (and the browser release's application layer) stamps this ID as its
`dispersion_estimator`; clients cannot set it. A record without it has an
unknown estimator.

## Live and saved spacing on recorded speech

Practice replayed the three CMU ARCTIC utterances in `web/app/sample/sample.wav`
through Chromium's fake microphone, three times as uncompressed PCM and three
times after one wideband Bluetooth speech codec (mSBC) encode/decode cycle.
Both inputs were 16 kHz mono. Practice streamed 44.1 kHz mono and saved each
capture for analysis. Waveform alignment placed the source phrase boundaries
at 3.21 s and 6.98 s on each capture's clock, relative to the source onset.

Each difference is the median of the accepted live packet spacings minus the
median of the saved timeline spacings for the same phrase. The table gives the
median difference across the three replays of each input.

**Run unknown** — Chromium fake-microphone replay (CMU ARCTIC PCM and mSBC). Numbers last changed on 2026-11-20 in `0a7166f1`.

| Source phrase | Uncompressed | After mSBC |
|---|---:|---:|
| `arctic_a0001` | −229 Hz | −226 Hz |
| `arctic_a0002` | −220 Hz | −296 Hz |
| `arctic_a0003` | −156 Hz | −179 Hz |
| Median across phrases | −220 Hz | −226 Hz |
| 25th to 75th percentile across phrases | −225 to −188 Hz | −261 to −203 Hz |

The live estimate read lower on every uncompressed phrase. The differences
shifted by +3 Hz, −75 Hz and −23 Hz respectively in the encoded replays. In a
separate replay of the uncompressed waveform through the live engine at 16, 24,
44.1 and 48 kHz (one run per rate), the whole-clip live median ranged from 981
to 1,020 Hz.
Measuring a physical headset's contribution requires simultaneous headset and
wired recordings of the same performance.

## Live peak filter and pole bandwidth

The live frame estimator fits an order-18 autocorrelation LPC to each 30 ms
frame and calls the three lowest accepted poles F1–F3. A pole is accepted by a
`PeakFilter` (`rust/crates/vocal-core/src/formant_peaks.rs`, exposed by the
`vocal_analyzer_core` binding): its frequency must sit strictly between
90 Hz and the ceiling and its bandwidth strictly inside the filter's bounds.
Bandwidth is the conventional pole bandwidth, `B = -fs ln|r| / π` for radius
`r` at sample rate `fs`, approximately the −3 dB width of a narrow isolated
peak (Smith, *Introduction to Digital Filters*, "Bandwidth of One Pole"). A
pole whose frequency or bandwidth is not finite gets its own rejected verdict,
`non_finite`. Until November 2026 the code compared `B / 2` against 40..1200;
`SHIPPED_PEAK_FILTER` is 80..2400 Hz in `B` and selects exactly the same poles, so
`live_lpc_f1_f3_v1` keeps its name and its stored values keep their meaning.
`inspect_frame_formants` lists every pole of a frame with its verdict.

The shipped floor is the mechanism behind the pitch dependence of the formant readings:
on a 30 ms Hamming frame, LPC fits a real formant 40–80 Hz wide at some pitches,
the floor drops it, and the next accepted pole takes its slot. On the within-take
grid's pattern (350, 900, 2200, 3200) Hz at 180 Hz the pole at 2189 Hz is 58 Hz
wide and rejected, so F3 reads 3106 Hz (`test_shipped_filter_rejects_the_narrow_pole_at_the_configured_third_peak`).

`NARROW_PEAK_FILTER` (0..800 Hz in `B`, the 0..400 candidate of the 5 November
2026 review) is an experimental option on `StreamingResonanceAccumulator` and
`estimate_live_resonance`. It is not the live path, has no estimator ID and is
never stamped on a record. Its cap was chosen on one klattwerk sweep, so that
sweep is tuning data; the checks below are separate inputs, through the public
API, at commit `4367f9290` plus this change
(`compare_filters.json` in the maintainer's local 2026-11-05 resonance handoff folder):

**Run** — `compare_filters.py` (synthetic harmonic and klattwerk vowels) on 2026-11-05 at `4367f9290` with uncommitted filter changes.

| Check | Shipped | Narrow |
|---|---:|---:|
| Harmonic fixtures, 50 conditions (two patterns × F0 80–210 Hz × scale 0.9–1.1, 2 s, median of readings ending 0.5–2.0 s): median \|error\| against configured (F3−F1)/2 | 100.0 Hz | 25.5 Hz |
| Same, 90th percentile | 818.6 Hz | 202.5 Hz |
| Same, 40 upward configured steps read upward / downward | 24 / 16 | 35 / 5 |
| klattwerk /u/ (378, 997, 2343 Hz; configured 982.5 Hz) median at F0 110 / 145 / 180 / 215 Hz | 964.4 / 960.0 / 671.2 / 680.2 | 964.4 / 960.0 / 987.4 / 962.0 |

The narrow filter's five remaining reversals are all in pattern (400, 2000,
2800, 3300) at F0 80, 95 and 130 Hz. Their mechanism is the cap, not the floor:
in the 840 Hz gap between F2 and F3 a surplus pole 500–550 Hz wide appears in
about four frames in ten, passes the 800 Hz cap, and becomes F3 (at 130 Hz and
scale 1.05, F3 reads 2150–2180 Hz in 29 of 74 frames and 2850–2930 Hz in the
rest). The same pattern's true F3 is fitted 430–490 Hz wide, so a lower cap
would trade one failure for another. The saved engine meets the same surplus
poles and penalizes them in its ceiling search
([measurement-methods.md](../design/measurement-methods.md)). Both filters
produced a reading in all 50 conditions. These fixtures are configured
Gaussian-envelope centers, not measured resonances; the 22-recording
one-speaker replay in the review is reported, not reproduced here.

## Live tolerance from frame-to-frame spread

The resonance exercise compares each live packet with a target on the live
estimator's own scale, so its tolerance comes from how far one packet's
dispersion moves from the take's median. `LIVE_RESONANCE_TOLERANCE_HZ` in
`exercises/library.py` is the 90th percentile of |packet dispersion − take
median| over 20 ms packets from the shipped `StreamingAnalyzer` path, rounded
up to the next 10 Hz:

**Run unknown** — `tests/test_realtime/test_resonance.py` (synthetic harmonic and klattwerk vowels). Numbers last changed on 2026-10-11 in `ba3e44bd`.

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
same synthetic vowels in the architecture review's measurement.

## Voicing and sample-rate bounds

Vowel segmentation derives pitch step from real voiced timestamps and their
original frame indices. Nearest-neighbor acceptance is bounded by half that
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
