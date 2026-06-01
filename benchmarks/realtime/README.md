# Realtime Calibration Notes

These checks compare live preview signals against batch analysis on deterministic
fixtures. They are design-data guardrails, not perceptual validation.

- Pitch: rolling median, p5, and p95 should stay within 5 Hz of the batch pitch
  frame-track summary on the sustained vowel fixture.
- Sibilants: streaming aggregates should stay close to the batch heuristic on
  the synthetic fricative fixture, with explicit tolerances for CoG, spread, and
  total duration.
- Resonance: the live resonance panel is experimental and hidden by default.
  Its fixture tolerance is intentionally broad and should not block the MVP
  unless output ordering or confidence gating breaks.

Future calibration work should add real microphone captures and user-level
acceptance criteria before tightening these tolerances.
