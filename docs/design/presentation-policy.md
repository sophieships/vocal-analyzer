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
overshoot is never near. Recordings, Progress and Practice share the rule and its wording
([near-margin.md](near-margin.md)). Progress compares distance to the personal band.

The resolved VoiceGoalProfile is the presentation policy: metric_targets are
reference ranges, target_bands and target_directions describe personal goals,
and classify_metrics controls reference-label display. The registry, prose,
Compare, and practice consume this same policy. Web JSON carries the reference
classification and the reference ranges, and no web surface draws them; prose and
CLI output honor the global `show_classification` setting.

A saved report is presented under the current goal profile and band overrides, like
every other surface, in both runtimes; the profile snapshot stored with it
(`provenance.profile`, ADR 0004) stays in the record (ADR 0010).

At 152 Hz with a feminine-reference personal target of 150–220 Hz, `target_state`
is `in` while reference classification remains `masculine`.

## Canonical default metric per family

Each metric family declares one canonical default field in
`summaries/metric_registry.py` (`_FAMILY_DEFAULT_KEYS`), and every surface shows that
field unless the user customizes a surface. The defaults are: Pitch, `f0` (median F0);
Resonance, `formant_dispersion`; Weight & quality, `hnr_db`; Spectral & sibilants,
`sibilant_cog`. The resonance family's canonical value is whole-recording formant dispersion
in Hz (D4, the slope over the F1–F4 medians): the report headline ("Resonance"), history,
benchmarks and Compare's headline row show it, next to its target band. Apparent tract length
in cm is a display unit. The reading and band edges use the same conversion from dispersion.
F1–F3 medians are dispersion's inputs and appear as detail in the CLI and exported reports.
F1–F3 spacing, (F3 − F1) / 2, is a separate descriptive quantity, "Resonance (F1–F3)", under that one name on the live gauge, the timeline, Compare's
timeline rows and the saved-take card. It follows the resonance unit setting
like D4, and it is never shown with a band or a score
(`docs/science/resonance-estimators.md`). Practice's Take settings panel also shows two
neutral, relative live readouts from `vocal-core` — streaming connected-speech `resonance_scale`
(`%` and ratio) and personal vowel snapshot shift (`%` vs the learner's calibrated baseline) —
and Recordings, Progress, and Compare surface saved `resonance_scale` alongside canonical D4
as a dimensionless ratio / relative `%` delta with explicit withholding reasons; none of these
is converted to D4 Hz/cm or shown with a band or score. There is no 0–100 resonance score:
resonance has a target range, and a score where 100 is best would reward overshoot.
Dispersion bands are continuity-oriented, with weaker perceptual validation than
speaking F0 (`docs/validation.md`).

## Recording names

Every web surface that names a recording uses one rule, `displayName` in
`web/app/recordings-format.ts`: the Recordings library
rows, the reading title, the phone header, the Player, Compare, the row menus, the
"Latest:" link and the failure notices. A practice take is named after its exercise, "Free practice"
or "Warmup, straw hum", with a comma between an exercise and its variant; labels stored as
"Practice — free practice" read the same. The exercise library titles carry the comma, so the
Practice picker and session plan show the same names; takes saved under the older
em-dash titles ("Warmup — straw hum") read with a comma. An uploaded file is its file name
without the audio extension ("2026.05.28.read_aloud"); since an upload is labeled with its file name, any
name loses an audio extension. A saved live-microphone session, whose file is always
`realtime-session.wav`, is "Live take". The date ("28 Oct", with the year outside this
year) and the length (m:ss, `recordingWhen`) sit beside the name, never inside it. Stored
labels are unchanged; this is a display rule.
