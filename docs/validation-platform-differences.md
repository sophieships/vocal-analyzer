# Platform differences

Part of the validation boundary in [validation.md](validation.md).

Native arm64 macOS and x86_64 (Linux, Docker, Rosetta) builds of the same
versions (Python 3.13.11, NumPy 2.2.5, Parselmouth 0.4.7) agree on which values
are missing for all 17 browser-parity fixtures, but give slightly different
values on 9 of them. The likely cause is fused multiply-add
contraction in Praat's LPC and cepstrum code in the arm64 wheel, the same
per-platform divergence that made the PVQD rated baseline fail on Linux. The project accepts these differences
rather than building its own Parselmouth wheel, so the native Mac CLI and server
can show numbers that differ from Linux, Docker and the browser by up to:

**Run unknown** — Native macOS arm64 versus x86_64 comparison (browser-parity fixtures). Numbers last changed on 2026-10-13 in `335da504`.

| Output | Largest arm64 vs x86_64 difference |
|---|---|
| Serialized formant tracks | 15.6 Hz (CMU speech); 12.9 Hz with a fixed ceiling; 1.4 Hz at 48 kHz without preprocessing; 0.7 Hz on the noisy vowel |
| `voice_quality.cpps_db` | 0.01 dB (speech; 250 Hz stereo vowel) |
| `formants.f2_median` | 0.2 Hz (48 kHz without preprocessing) |
| `formants.f3_median`, `formants.per_vowel.aggregate.f3_median` | 0.1 Hz (speech, per-vowel mode) |
| `formants.f4_median` | 0.1 Hz (noisy vowel) |
| `voice_quality.h1_a3_db` | 0.01 dB (48 kHz without preprocessing) |
| `intensity_contour` | 0.1 dB at one point (speech with fixed pitch) |

The median, CPPS, and H1-A3 differences are within their tolerances in
`src/vocal_analyzer/benchmark_reader/tolerances.py`; serialized tracks and
individual `intensity_contour` points have no tolerance there.
