# Practice vocabulary

Use these terms in code, interface copy and documentation.

| Term | Meaning | Not called |
|---|---|---|
| Goal band | The learner's effective pitch or resonance band from the goal profile and overrides, e.g. 165–255 Hz | target, reference profile |
| Exercise target | The instantaneous value a drill scores against, e.g. 180 Hz, or a contour of targets over time | goal |
| Tolerance | The exercise's accepted deviation from its target, in cents (`tolerance_unit`), e.g. ±95 cents | near margin |
| Exercise window | Target ± tolerance, e.g. about 170–190 Hz | band |
| Near margin | The display-only extension of a goal band's edge (R2: 1 ST pitch, 0.5 ST resonance, 2× tolerance floor) | tolerance |
| Anchor | The pitch an exercise target derives from, with a source: default (180 Hz), recording-derived (history median), saved (practice override), assessment | recent median |
| Live snapshot reference | A pinned resonance value from the current live estimator with its vowel, chain step and pitch context; neutral, unscored | goal, target |
| Supplied text | The sentence, line, passage or chain step shown to the learner, with a content ID from its corpus (practice corpus or assessment stimulus) | prompt, phrase (except `phrase_text`, kept for compatibility) |
| Segment | One unit of supplied text with its own feedback visibility and advance rule | step, line, stage, sentence (in code) |
| Sequence | An ordered list of segments with an end rule and a start rule | set, chain, passage, level (in code) |
| Feedback exposure | Which of Guide, Glance or Blind the learner saw, per capture-clock interval | mode (when recorded) |
| Take context | Everything frozen at Start that identifies what a score means | metadata |
| Score method | `score_version`, `error_unit`, tolerance and unit, contour version and the F20 separation policy | scoring |

UI copy: "Goal band", "This exercise's target", "Saved practice anchor", "Default anchor (180 Hz)", "Live snapshot reference". Docs and tour use the same strings.

Comparison identity uses the effective goal bands and directions, independent of
units, theme and chant level. Its fingerprint rounds Hz half away from zero to
one decimal place. Definition digests use sorted JSON keys and the same precision
for all numbers (including integer-valued numbers), with no whitespace.
