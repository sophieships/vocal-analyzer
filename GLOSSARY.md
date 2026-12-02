# Vocal Analyzer practice

How the app names the things a learner practices against and the records a take leaves behind. Use these terms in code, interface copy and documentation.

## Language

**Your band**:
The learner's effective pitch or resonance band from the profile and overrides, e.g. 165–255 Hz.
_Avoid_: goal band, target band, pitch target, target, reference profile

**Profile**:
The setting that picks the bands: one of the three reference profiles, or Tracking only, which has no bands.
_Avoid_: base profile, Tracking only (no target)

**Exercise target**:
The instantaneous value a drill scores against, e.g. 180 Hz, or a contour of targets over time.
_Avoid_: goal

**Tolerance**:
The exercise's accepted deviation from its target, in cents (`tolerance_unit`), e.g. ±95 cents.
_Avoid_: near margin

**Exercise window**:
Target ± tolerance, e.g. about 170–190 Hz.
_Avoid_: band

**Near margin**:
The display-only extension of a band's edge (R2: 1 ST pitch, 0.5 ST resonance, 2× tolerance floor).
_Avoid_: tolerance

**Anchor**:
The pitch an exercise target derives from, with a source: default (180 Hz), recording-derived (history median), saved (practice override), assessment.
_Avoid_: recent median

**Live snapshot reference**:
A pinned resonance value from the current live estimator with its vowel, chain step and pitch context; neutral, unscored.
_Avoid_: goal, target

**Apparent tract length**:
The resonance display in centimeters, calculated as the speed of sound divided by twice the formant spacing. It describes an idealized tube with that spacing. A band shown in centimeters uses the same conversion as the reading.

**Supplied text**:
The sentence, line, passage or chain step shown to the learner, with a content ID from its corpus (practice corpus or assessment stimulus).
_Avoid_: prompt, phrase (except `phrase_text`, kept for compatibility)

**Segment**:
One unit of supplied text with its own feedback visibility and advance rule.
_Avoid_: step, line, stage, sentence (in code)

**Sequence**:
An ordered list of segments with an end rule and a start rule.
_Avoid_: set, chain, passage, level (in code)

**Feedback exposure**:
Which of Guide, Glance or Blind the learner saw, per capture-clock interval.
_Avoid_: mode (when recorded)

**Take context**:
Everything frozen at Start that identifies what a score means.
_Avoid_: metadata

**Score method**:
`score_version`, `error_unit`, tolerance and unit, contour version and the F20 separation policy.
_Avoid_: scoring

**Median offset**:
The signed median of a cents-scored take's offsets from its exercise target, e.g. −40 cents (below the target); saved as `median_offset`.
_Avoid_: error, accuracy

**Offset spread**:
The interquartile range of those offsets, shown as "Middle half of offsets spans N cents"; saved as `offset_iqr`.
_Avoid_: variance, consistency

**Adaptive target**:
The saved anchor that Constant pitch and Chant move 50 cents toward the learner's band after a qualifying saved take, or 50 cents back after a stable miss away from it, within 60–700 Hz.
_Avoid_: auto target, difficulty

**Proposal**:
The next take's anchor the recap offers, e.g. "target steps up to 185.3 Hz when you save"; written only on Save, and cancelled by "Keep today's target", Discard, a band edit or "Use my recordings".
_Avoid_: suggestion, step (for a value not yet saved)

**Starting target**:
The pitch a first usable Constant pitch or Chant take offers as the saved anchor while the anchor is the 180 Hz default, from the take's median, e.g. "Use 120 Hz as my starting target"; shown only after the rating or Skip, saved at once on accept, and the initial anchor of later steps.
_Avoid_: first-use anchor, measured anchor

**Step context**:
What a saved anchor was stepped for, stored beside it in `target_overrides.pitch.step_context`: the initial anchor, goal fingerprint, goal edges and direction. A retreat stops at its initial anchor.
_Avoid_: history

**Session**:
Practice's plan for today, made of stages (warmup, drill, carryover), e.g. "Higher pitch".
_Avoid_: ladder, plan (in copy)

**Stage**:
One part of a session: an exercise with a suggested length.
_Avoid_: rung, step

**Take**:
Something recorded in Practice, before or after it is saved.
_Avoid_: recording, for something that can be an added file

**Recording**:
Anything listed in Recordings: an added file or a saved take.
_Avoid_: take, session, entry (in copy)

**Reading**:
What Recordings shows for one recording.
_Avoid_: report

**Recordings**:
The page that lists recordings.
_Avoid_: Studio (in copy)

**The analyzer**:
The download that runs analysis in the browser version, and the Settings section that holds it.
_Avoid_: analysis runtime, analysis engine, acoustic runtime, package (in copy)

**Persistent storage**:
Browser storage the browser will not clear to free space.
_Avoid_: protected from clean-up

**Edited transcript**:
A recording's words as the person corrected them, kept beside the words Whisper gave, with each word timed against Whisper's and marked when Whisper did not write it there; a re-analysis can run with it in place of Whisper's words.
_Avoid_: corrected transcript, custom words

## Interface copy

"Your band", "This exercise's target", "Saved practice anchor", "Default anchor (180 Hz)", "Live snapshot reference", "Middle half of offsets spans N cents". Docs and tour use the same strings.

## Comparison identity

Comparison identity uses the effective bands and directions, independent of
units, theme and chant level. Its fingerprint rounds Hz half away from zero to
one decimal place. Definition digests use sorted JSON keys and the same precision
for all numbers (including integer-valued numbers), with no whitespace.
