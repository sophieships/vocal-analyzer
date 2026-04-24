# Validation Boundary

Vocal Analyzer is a descriptive acoustic analysis tool. Its metrics are useful
for tracking pitch, resonance proxies, voice quality, and recording conditions
over time; they are not a validated perceptual prediction model.

## Evidence tiers

### Externally anchored

- Pitch and formant validation are planned for v1.0 gold-standard lanes, but
  those lanes remain gated on corpus sourcing and license verification.
- The sustained-vowel suite is an acoustic continuity anchor for formant
  behavior, not a listener-outcome claim.

### Continuity-tested

- Whole-recording pitch, formants, HNR, voice-quality fields, sibilants, and
  derived controls are compared against blessed benchmark baselines.
- `public-seed` remains the whole-recording continuity baseline for history,
  comparisons, and regression wrappers.

### Descriptive only

- Speaker similarity is a user-enrolled tracking cue, not speaker verification.
- F0 / spectral-tilt coherence and sibilant summaries are contextual acoustic
  cues, not validated gender-perception predictors.

## Tolerance policy

Continuity suites use the module-global tolerances in
`benchmarks/tolerances.py`. Gold-standard suites may add manifest-level
overrides once externally sourced expected values are generated from verified
reference material.
