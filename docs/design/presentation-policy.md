# Presentation policy

Measurements are acoustic observations and never change when a profile, target,
or display preference changes.

Reference classification uses immutable population reference ranges. Personal
bounds never reshape those ranges. Missing measurements have no classification.

A personal target is a separate band and direction: feminine-reference targets
approach upward, masculine-reference targets approach downward, and androgynous
and expressiveness targets approach their center. Tracking-only has no target;
saved overrides do not manufacture one. Target membership uses inclusive edges.
Outside the band, a value within the metric's near margin of an edge is near and
further out it is outside; the margins are bounded, so an arbitrarily large
overshoot is never near. Studio, Home and Practice share the rule and its wording
([near-margin.md](near-margin.md)). Progress compares distance to the personal band.

The resolved VoiceGoalProfile is the presentation policy: metric_targets are
reference ranges, target_bands and target_directions describe personal goals,
and classify_metrics controls reference-label display. The registry, prose,
Compare, and practice consume this same policy. Web JSON retains reference
classification for client-side per-surface coding preferences; prose honors the
global display setting. CLI output honors that setting throughout.

A saved report is presented under the profile snapshot stored with it
(`provenance.profile`, ADR 0004) until the person asks to re-present it under the
current profile; `summaries.presentation.saved_report_profile` makes that choice for
both runtimes (ADR 0007, point 4).

At 152 Hz with a feminine-reference personal target of 150–220 Hz, target_state
is `in` while reference classification remains `masculine` (when coding is on).
#517's example contradicted its own requirement that target overrides never change
reference classification; this design follows the requirement, and was agreed in
#517 before it was implemented.

## Canonical default metric per family

Each metric family declares one canonical default field in
`summaries/metric_registry.py` (`_FAMILY_DEFAULT_KEYS`), and every surface shows that
field unless the user customises a surface. The defaults are: Pitch, `f0` (median F0);
Resonance, `formant_dispersion`; Weight & quality, `hnr_db`; Spectral & sibilants,
`alpha_ratio`. Resonance is formant dispersion in Hz on every surface, next to its target
band. Vocal-tract length in cm is derived from dispersion and is only a display unit;
F1–F3 are dispersion's inputs and appear as detail. There is no 0–100 resonance score:
resonance has a target range, and a score where 100 is best would reward overshoot.
Dispersion bands are continuity-oriented, with weaker perceptual validation than
speaking F0 (`docs/validation.md`).
