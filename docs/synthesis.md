# Synthesis sketches

A synthetic sketch of your measurements, not your voice.

The sketch renders parametric sonorant audio from measured or target controls.
It cannot invert a natural recording or preserve speaker identity. Following
[klattwerk's pinned limitations](https://github.com/sophieships/klattwerk/blob/54e6298570fd6d1f878854c7406e31a814365a66/docs/LIMITATIONS.md#scientific-limitations),
F5 is not identifiable from the output, F4 remains diagnostic, and F2 can be
ambiguous at high F0 because sparse harmonics undersample the resonances.
Residual spectral tilt depends jointly on the tract, OQ, F0 and estimator.

## Measurement and target mapping

Measured F0 is the pitch median. F1–F3 and available F4 use whole-recording
medians. The existing least-squares dispersion fit over available F1–F4 supplies
D; absent F4 and all F5 use the odd-quarter-wave frame
D/2, 3D/2, 5D/2, 7D/2, 9D/2. Missing voiced pitch or F1–F3 prevents a sketch.

Targets use the geometric pitch-band midpoint and arithmetic dispersion-band
midpoint. With a vowel, F1–F3 blend the Hillenbrand et al. (1995), Table V,
men's and women's /a i u/ values with
`clamp(log(D/1000)/log(1.17), 0, 1)`. This matches the pinned klattwerk
`tube_profile` and `vowel_track`; F4/F5 retain the tube frame.

## Source-control sketches

These maps are sketches by construction. The coefficients are chosen controls;
they are not calibrated inversions of acoustic measurements.

| Measurement source | Control rule | Direction and basis |
| --- | --- | --- |
| Corrected H1–H2 (dB) | `OQ = clamp(0.6 + 0.02 H1–H2, 0.4, 0.8)`; absent: 0.6 | Higher H1–H2 gives larger OQ, following the Holmberg/Hanson direction. |
| LTAS spectral slope (dB/oct) | `tilt = clamp(-slope - 6, 0, 24)` dB; absent: 0 | More negative slope gives more attenuation; the -6 dB/oct zero is a sketch choice. |

Aspiration is `0.47 × breathiness` dB from the 0–100 voice-quality perception
metric only when corrected H1–H2 exceeds 10 dB; otherwise it is zero. Missing
metrics receive provenance notes. Target sketches use OQ 0.6 and zero tilt and
aspiration. Fant-style affine bandwidths match klattwerk's B1–B3 rule:
`clamp(30+.08F1,40,130)`, `clamp(40+.04F2,60,200)`,
`clamp(60+.04F3,100,300)` Hz; B4/B5 are `60+.04F4` and `70+.04F5` Hz.
Rendering uses 40 ms amplitude ramps, mild pitch declination and seeded PCM16
output normalized to a 0.95 peak.
