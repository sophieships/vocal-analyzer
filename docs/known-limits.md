# Known Limits

Vocal Analyzer does not claim any of the following:

- Perceived-gender correlation or listener-outcome prediction.
- Perceptual prediction outside the PVQD CAPE-V voice-quality artifact's
  severity/roughness/breathiness/strain boundary.
- Transfeminine outcome validation.
- Accent, dialect, device, microphone, room, codec, or target-population
  robustness beyond the exact benchmark rows and synthetic stressors tested.
- Clinical diagnosis or voice-health screening.
- Speaker verification.
- Pronunciation scoring, accent assessment, or phone-level correctness
  claims from optional alignment layers.

The project can still describe acoustic changes inside a recording, compare
those changes to continuity baselines, and report selected acoustic pitch,
formant, synthetic voice-quality, PVQD natural-speech acoustic checks, and the
PVQD-validated CAPE-V voice-quality perception readout when the blessed model
artifact is present. The robustness subset can also report
constructed-stressor warning behavior, missing rates, confidence downgrades,
and control-minus-clean drift. Claims beyond that boundary need separate
corpus work, protocol design, and validation.

## Uncited-but-tested thresholds

Some detector thresholds are empirically tuned operating points, not values
derived from a literature source. They are documented at their definition and
covered by tests (boundary tests where noted there), but carry no external
citation: the sibilant
detector's high-band ratio, relative-dB, zero-crossing, segment-duration,
segment-gap, and center-of-gravity floors (`engine/sibilants.py`); the
realtime per-metric analysis windows and adaptive noise-floor gate constants
(`realtime/analyzer.py`); the formant-ceiling search's plausibility bands
and identity-continuity weight and tolerance (`engine/formant_analysis.py`,
`PLAUSIBLE_*`, `FORMANT_IDENTITY_WEIGHT`, `FORMANT_IDENTITY_TOLERANCE_RATIO`);
and the clipping-warning fraction
(`engine/quality.py`, `CLIPPING_WARNING_FRACTION`).

## Deferred

- Rated listener-study or partner-corpus work for perceived-gender perception.
- Accent and speaker-diversity sweeps such as VCTK or L2-ARCTIC.
- Real-device, real-room, microphone, and codec corpora with license-clean
  redistribution paths.
- External anchors for sibilant metrics.
- Natural-speech pitch/formant expansion and additional license-clean
  voice-quality anchors beyond PVQD.
- Broader-language phone/vowel alignment beyond the current English-scoped
  timing layer.

- Residual H1* is experimental descriptive data, never the preferred voice-quality
  value: within-recording regression removes level information. The preferred
  ladder starts with H1*-A3*, then corrected H1*-H2*, then eligible raw H1-H2.
- PVQD perception is validated only within the source CAPE-V recording protocol
  and population, not arbitrary microphones, tasks, languages or noise. Its MAE
  is typical held-out population error, not a per-recording interval. Missing or
  insufficient acoustic features and low signal quality refuse prediction;
  accepted rows requiring imputation are experimental. See the
  [voice-quality guide](user/en/voice-quality.md#pvqd-perception-limits).
- Undefined harmonicity is unavailable (`null`), not 0 dB; PVQD receives a missing
  feature. Entirely unvoiced recordings still fail the existing analysis-level
  usable-audio gate before a complete report can be produced.
