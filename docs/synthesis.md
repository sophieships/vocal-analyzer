# Synthesis sketches

A synthetic sketch of your measurements, not your voice.

The sketch renders parametric sonorant audio from measured or target controls.
It cannot invert a natural recording or preserve speaker identity. Following
[klattwerk's pinned limitations](https://github.com/sophieships/klattwerk/blob/54e6298570fd6d1f878854c7406e31a814365a66/docs/LIMITATIONS.md#scientific-limitations),
F5 is not identifiable from the output, and F2 can be
ambiguous at high F0 because sparse harmonics undersample the resonances.
Residual spectral tilt depends jointly on the tract, OQ, F0 and estimator.

## Source-control sketches

These maps are sketches by construction. The coefficients are chosen controls;
they are not calibrated inversions of acoustic measurements.

| Measurement source | Control rule | Direction and basis |
| --- | --- | --- |
| Corrected H1–H2 (dB) | `OQ = clamp(0.6 + 0.02 H1–H2, 0.4, 0.8)`; absent: 0.6 | Higher H1–H2 gives larger OQ, following the Holmberg/Hanson direction. |
| LTAS spectral slope (dB/oct) | `tilt = clamp(-slope - 6, 0, 24)` dB; absent: 0 | More negative slope gives more attenuation; the -6 dB/oct zero is a sketch choice. |
| Breathiness (0–100 perception score) | `aspiration = 0.47 × breathiness` dB when corrected H1–H2 exceeds 10 dB; otherwise 0 | Breathy voice with a strong first harmonic gets audible aspiration noise. |
