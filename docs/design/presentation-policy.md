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
