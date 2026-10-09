# Presentation policy

Measurements are acoustic observations and never change when a profile, target,
or display preference changes.

Reference classification uses immutable population reference ranges. Personal
bounds never reshape those ranges. Missing measurements have no classification.

A personal target is a separate band and direction: feminine-reference targets
approach upward, masculine-reference targets approach downward, and androgynous
and expressiveness targets approach their center. Tracking-only has no target;
saved overrides do not manufacture one. Target membership uses inclusive edges.
Practice near states have bounded margins; an arbitrarily large overshoot is
never near. Progress compares distance to the personal band.

The resolved VoiceGoalProfile is the presentation policy: metric_targets are
reference ranges, target_bands and target_directions describe personal goals,
and classify_metrics controls reference-label display. The registry, prose,
Compare, and practice consume this same policy. Web JSON retains reference
classification for client-side per-surface coding preferences; prose honors the
global display setting. CLI output honors that setting throughout.

At 152 Hz with a feminine-reference personal target of 150–220 Hz, target_state
is `in` while reference classification remains `masculine` (when coding is on).
This intentionally resolves the contradictory #517 example in favor of its
explicit requirement that target overrides never change reference classification.
This design was agreed before implementation during the architecture-review run.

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
