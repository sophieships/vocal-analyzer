# Adaptive Pitch Target

## Summary

Every pitch exercise is scored in cents against targets built from one pitch anchor. The anchor is
the median of the learner's recent analyzed recordings (`history`), 180 Hz when there are none
(`default`), or a practice anchor saved in `target_overrides.pitch.anchor` (`saved`). After a
**Constant pitch** or **Chant** take, Practice proposes the next take's anchor and saves it only
with the take. The user-facing account is `docs/user/en/exercises.md`.

## Where it lives

| Concern | Code |
|---|---|
| Cents tolerances | `exercises/library.py` (`tolerance_unit="cents"`); scoring in `exercises/scoring.py` |
| Saved anchor in target derivation | `rust/crates/vocal-core/src/exercise_targets.rs` (`exercises/targets.py` `exercise_target_profile(saved_pitch_anchor_hz=)`); read by `web/api.py` and `web/browser-runtime/browser_entry.py` |
| Write bounds | `web/api.py` preferences PATCH and `web/app/storage/preferences.ts` reject a new anchor outside 60–700 Hz (`catalog.json` `pitch_anchor_bounds_hz`); a stored one keeps its bounded read |
| Step rule | `web/app/practice/adaptive-target.ts` (pure) |
| Recap lines | `web/app/practice/cents-scoring.ts` |
| Surface | `web/app/practice/pitch-target.ts`, a Practice registry module |

## Step rule

Evidence is the take's cents-unit frame scores that the host counts (voiced, gated, no reason).
A take is usable when it has at least 2 s scored, the scored frames cover at least 4/5 of the
interval from the first scored frame's start to the last one's end, and `takeQuality` is `fine`.

- Advance: median within ±75 cents and at least 4/5 of scored frames within tolerance, compared
  by raw counts (`within * 5 >= scored * 4`; 319 of 400 fails). The anchor moves 50 cents toward
  the goal band.
- Retreat: median beyond 75 cents on the side away from the goal and at least 4/5 of scored frames
  beyond 75 cents on that side. The anchor moves 50 cents away from the goal.
- Hold otherwise, and when the anchor is inside the goal band.

The next anchor is clamped to a corridor: from `min(initial, goal_low · 2^(−tol/1200))` to
`max(initial, goal_high · 2^(tol/1200))`, intersected with 60–700 Hz. A clamp that lands on the
current anchor (0.1 Hz) is a hold. The initial anchor comes from `step_context` when its goal
fingerprint, edges and direction match the take's frozen target, else from the current anchor.

50 cents and 75 cents are chosen progression parameters. No perceptual study sets either value.

## Step context

`target_overrides.pitch.step_context` is a JSON string:
`{"initial_anchor_hz", "goal_fingerprint", "goal_low_hz", "goal_high_hz", "goal_direction"}`.
It is written with every saved anchor and survives reload and backup export/import as part of
preferences. Settings drops it when it saves a band edit and keeps the anchor.

## Writes

- A proposed step is written in `onSaved` only, after re-checking that the live goal band and the
  exercise list's anchor still match the take's frozen context. A change is reported and nothing
  is written. Discard and **Keep today's target** write nothing. Keep shows before the rating for
  every take whose context could step (stepping kind, pitch target, a saved or recording-derived
  anchor, a goal band), so pressing it reveals nothing about the outcome.
- With source `default`, nothing steps. A usable take offers the measured median
  (`anchor · 2^(median/1200)`, 0.1 Hz); accepting writes it at once with itself as initial anchor.
- **Use my recordings** writes the override without `anchor` and `step_context` (the band stays,
  or the override goes when there is none) and cancels a pending step; a recap that shows the step
  then says the next target is not moved.
- After a write the module reloads the exercise list and locks Start until the list carries the
  written anchor (or no saved anchor after a reset); a failed reload offers **Retry**.
- A failed write keeps the last confirmed target and offers **Retry**.

## Comparisons

The recap's delta compares `percent_in_target` only across takes whose
`contextKey` (`web/app/practice/take-context.ts`) matches: exercise and digest, score method, goal
fingerprint, anchor to 0.1 Hz, supplied text and feedback exposure. The digest hashes the exercise
definition without its display text (title, summary, cue and the sequences' and segments' titles
and descriptions, `DIGEST_DISPLAY_FIELDS` in the same file), so rewording an exercise keeps its takes
comparable; a change to targets, tolerance, timing, supplied text or a segment's instruction starts a
new comparison.
