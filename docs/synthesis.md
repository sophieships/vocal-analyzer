# Synthesis sketches

A synthetic sketch of your measurements, not your voice.

The sketch renders parametric sonorant audio from measured or target controls.
It cannot invert a natural recording or preserve speaker identity. Following
[klattwerk's pinned limitations](https://github.com/sophieships/klattwerk/blob/ae2f6eef59d342b58e63125f85d638211b5e48c0/docs/LIMITATIONS.md#scientific-limitations),
F5 is not identifiable from the output, and F2 can be
ambiguous at high F0 because sparse harmonics undersample the resonances.
Residual spectral tilt depends jointly on the tract, OQ, F0 and estimator.

## Source-control sketches

OQ and aspiration are uncalibrated sketch choices. Tilt is fitted to synthetic
measurements relative to each sketch's untilted slope.

| Measurement source | Control rule | Direction and basis |
| --- | --- | --- |
| Corrected H1–H2 (dB) | `OQ = clamp(0.6 + 0.02 H1–H2, 0.4, 0.8)`; absent: 0.6 | Higher H1–H2 gives larger OQ, following the Holmberg/Hanson direction. |
| LTAS spectral slope (dB/oct) | Render the sketch at tilt 0 and measure its LTAS slope `s_ref` with the same estimator; `tilt = clamp(3.7 (s_ref − slope), 0, 24)` dB; absent: 0 | The untilted slope depends on vowel and F0 (−14 to +0.2 dB/oct over /a i u/ at 110–220 Hz), so the zero is measured per sketch. The factor 3.7 is fitted on a 45-render grid (F0 110/165/220 Hz, /a i u/, tl 0–24 dB); inverse error ≤ 3.6 dB. |
| Breathiness (0–100 perception score) | `aspiration = 0.47 × breathiness` dB when corrected H1–H2 exceeds 10 dB; otherwise 0 | Breathy voice with a strong first harmonic gets audible aspiration noise. |

`POST /api/v1/synthesis/sketch` returns the sketch's parameters and WAV audio
(base64) in one JSON body. It returns 503 `synthesis_unavailable` without
klattwerk, 422 `sketch_unavailable` with the reason when a sketch cannot be
built, and 404 `session_not_found` for an unknown session.
