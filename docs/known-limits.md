# Known Limits

Vocal Analyzer v1.0 does not claim any of the following:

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
(`realtime/analyzer.py`); and the clipping-warning fraction
(`engine/quality.py`, `CLIPPING_WARNING_FRACTION`).

## Deferred to v1.1

- Rated listener-study or partner-corpus work for perceived-gender perception.
- Accent and speaker-diversity sweeps such as VCTK or L2-ARCTIC.
- Real-device, real-room, microphone, and codec corpora with license-clean
  redistribution paths.
- External anchors for sibilant metrics.
- Natural-speech pitch/formant expansion and additional license-clean
  voice-quality anchors beyond PVQD.
- Broader-language phone/vowel alignment beyond the current English-scoped
  timing layer.
