# Metric Model V2

## Summary

This document captures the post-compatibility direction for `vocal-analyzer`'s
analysis result model after the scientific-audit refresh that landed adaptive
pitch, corridor-based formant ceiling selection, corrected voice-quality
metrics, confidence warnings, intensity tracking, and updated public
benchmarks.

The current product still preserves compatibility with historical payloads and
displays. Metric Model V2 is the point where we describe what should remain
classified, what should remain descriptive-only, and how we can transition
cleanly without losing continuity for saved sessions, history views, or
benchmarks.

## Current State

The current analysis payload now includes:

- `pitch`: primary classified metric, with semitone variability and adaptive
  floor/ceiling provenance.
- `formants`: whole-recording continuity baseline plus additive per-vowel
  detail.
- `harmonicity`: descriptive clarity/noise context.
- `voice_quality`: structured `raw_h1_h2_db`, `corrected_h1_h2_db`, `h1_a3_db`,
  and `preferred_metric`.
- `intensity`: uncalibrated mean dB-like intensity from Praat.
- `measurement_warnings`: analysis-time caution messages for high-F0 and
  source-filter coupling conditions.
- `spectral_tilt`: compatibility alias sourced from raw H1-H2.

Compatibility guarantees currently in force:

- Whole-recording formants remain the continuity baseline for history,
  benchmarks, and comparisons.
- `spectral_tilt` remains serialized for legacy consumers, even though voice
  quality is now interpreted descriptively.
- Benchmark normalization strips raw `vowel_segments` and `vowel_summaries`,
  comparing aggregate metrics only.

## Classified vs Descriptive Metrics

Metric Model V2 should formalize two product classes of metrics.

### Classified

- `pitch.median`
  - remains a classified perceptual cue
  - boundary values should continue to be literature-backed and explicitly
    documented
- `formants.whole_recording.formant_dispersion_hz`
  - remains a classified resonance-spacing proxy
  - should stay preferred over raw F1/F2/F3 for classification surfaces

### Descriptive

- `voice_quality`
  - remains descriptive-only
  - `H1*-A3*` is preferred when available, with `corrected H1*-H2*` and then
    raw `H1-H2` as fallback
  - should not drive a masculine/androgynous/feminine label
- `harmonicity.mean_hnr_db`
  - remains descriptive clarity context
- `intensity.mean_db`
  - remains descriptive because it is not calibrated SPL
- raw formants (`F1/F2/F3/F4`)
  - remain descriptive because they are vowel-content dependent
- `measurement_warnings`
  - remain explanatory metadata rather than scored outputs

## Continuous Scoring Direction

The current `MetricRanges.position()` output is a useful bridge toward a future
continuous model. Metric Model V2 should build on that rather than introducing a
second incompatible scoring surface.

Recommended direction:

- keep discrete labels only for pitch and formant dispersion in the short term
- expose normalized positions for those classified metrics wherever we show
  progress or comparisons
- avoid rolling descriptive metrics into one blended "gender score"
- if a future composite score is introduced, require explicit weighting,
  provenance, and validation against perceptual outcomes

Non-goals for the first V2 implementation:

- no single global femininity / masculinity score
- no hidden weighting of descriptive metrics into a classified output
- no reinterpretation of legacy `spectral_tilt` values as validated classes

## Schema and Versioning

The current payload can evolve into Metric Model V2 without a destructive break
if we version behavior rather than removing compatibility fields immediately.

Recommended schema policy:

- keep `voice_quality` as the canonical source-quality structure
- keep `spectral_tilt` as a legacy alias for at least one compatibility window
- add an explicit schema or interpretation version when we first ship a
  consumer-visible V2 contract
- keep whole-recording formant aggregates stable so benchmark history remains
  comparable across versions

Suggested migration steps:

1. Introduce an explicit schema/version field on saved analysis payloads.
2. Move UIs and reports to read `voice_quality` first and `spectral_tilt` only
   as fallback.
3. Keep benchmark comparisons focused on aggregate numeric metrics, not raw
   vowel segment detail.
4. Remove legacy-only rendering paths only after saved-session migration and at
   least one full benchmark cycle confirm parity.

## Validation Plan

Metric Model V2 should be treated as a validation project, not just a schema
cleanup.

Validation work should include:

- regression confirmation against blessed public benchmark suites
- targeted fixture coverage for high-F0 and source-filter-coupling edge cases
- saved-session compatibility checks across historical payload shapes
- review of classification boundary changes against known boundary controls
- explicit user-facing copy review for descriptive vs classified terminology

## Out of Scope

The following are important but intentionally out of scope for this document's
first implementation phase:

- WLP-AME or other weighted long-term average spectrum measures
- FormantPath or trajectory-based resonance modeling
- LTAS-based source measures
- intonation and prosody scoring beyond current pitch variability surfaces
- TWVQ or questionnaire integration
- calibrated SPL workflows
- new benchmark corpora beyond the existing public and sustained-vowel suites

## Decision Record

Metric Model V2 adopts these working decisions:

- pitch and whole-recording formant dispersion remain the only classified
  headline metrics
- voice quality stays descriptive-only
- continuous position is preferred over new hard categories when we need a
  progress surface
- legacy compatibility is preserved explicitly rather than implicitly
- future composite scoring requires separate validation before productization
