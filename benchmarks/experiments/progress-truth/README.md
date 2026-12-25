# Does Progress tell the truth over a year?

Two hundred simulated learners live through a year that is known in advance. Their records go
through the shipped Progress code, and every statement and drawn line is compared with what
happened. The simulation shows which statements can be wrong and why. Its rates depend on the
spreads assumed below, so they do not estimate how often a real learner is misled.

## Run

```sh
npm ci --prefix tests/web_golden
TZ=UTC node_modules/.bin/tsx benchmarks/experiments/progress-truth/run.ts 200 1 3
TZ=UTC node_modules/.bin/tsx --test benchmarks/experiments/progress-truth/progress-truth.test.ts
```

The arguments are the number of learners, the seed, and the spread in dB of both room noise and
speaking level. A run takes about three minutes on four cores.
[`results.md`](results.md) holds the output for a 3 dB spread and
[`results-quiet-room.md`](results-quiet-room.md) for 1 dB. Intervals resample whole learners, because
one learner's visits share most of their records.

## Design

- **Learners.** Twenty for each history: no change; a steady gain of 3 to 5 semitones; the same
  gain that fades; a plateau after four months; a month off that costs one semitone; two weeks of
  illness two semitones lower; a new microphone; a saved anchor that rises toward the band while
  the speaking voice stays the same; a different exercise each week; and, after three months,
  practice only on days in the upper third.
- **Practice.** Three days a week, each kept with probability 0.85: a hum and a drill in Guide,
  then the Blind carryover prompt. Half the learners begin the day with a Blind take. Seventy
  percent also record a weekly reading of 22 s voiced. Every take is saved and analyzed.
- **Shipped code.** The exercise library, anchors and targets come from the WebAssembly core. The
  take context, take summary, page text, chart data and comparison link come from `web/app`.
  Recordings are not synthesized: the study draws each measured value from its known level and
  spread.
- **Visits.** Progress is opened every four weeks for pitch, resonance, expressiveness and
  resonance scale, each over 30 days, 90 days and All, with the feminine reference bands.
- **Contradicted.** A trend is wrong when the voice did not move that way between the days it
  covers. A series counts as rising or falling when its last dot is at least a twentieth of the
  chart's height from its first. A Blind summary counts as rising or falling at 10 points.
  "Too few comparable days" is wrong when the learner has Blind takes of that exercise, on one
  microphone, on at least three days in the range.

| Assumed spread, one standard deviation | Value | Source |
| --- | --- | --- |
| Pitch from day to day | 0.6 semitones | Small published studies suggest 0.5 to 1 |
| Pitch between short takes on one day | 0.8 semitones | Below the 1.11 measured on 6 s of speech ([no-change study](../../NO_CHANGE.md)) |
| Pitch of a 22 s voiced reading | 0.32 semitones | Measured on 48 s recordings in the same study |
| Dispersion of a reading, of a short take | 34 Hz, 60 Hz | Measured in the same study |
| Dispersion from day to day | 15 Hz | None found; assumed |
| Resonance scale | From its published change floor, plus 1% a day | The daily part is assumed |
| Room noise and speaking level | 3 dB each | None found; assumed, so 1 to 5 dB are compared |

## Results

Two hundred learners, seed 1, 3 dB of room and level spread, 13 visits a learner. Brackets give 95%
intervals.

| What Progress says | How often the known year contradicts it | Cause |
| --- | --- | --- |
| "Too few comparable days for a pitch trend", in 88% of Blind carryover summaries | 99% [99, 100] of 6,571 | In 60%, the comparison key changed: it holds the pitch anchor to 0.1 Hz and a digest of the exercise's targets, and both follow the median of the newest 100 recordings. In 40%, a false setup change removed the earlier takes |
| "Recording setup changed", on one microphone | All 6,908, for every learner | Each reading is compared with every earlier one since the last change, so the chance of a 15 dB difference grows with the number of recordings |
| Three daily percentages, "oldest first" | 26% [21, 31] of carryover and 31% [24, 39] of retention summaries rose 10 points or more with no gain | Three days of short takes spread that much |
| "How your expressiveness has moved" | All 480; no learner's expressiveness changed | The title does not depend on the readings |
| "Practice takes show on the pitch view only" | All 23,400 | Saved practice takes are also dots on the solid line of every view |
| "Hear one date against another" | 44% [39, 49] pair an exercise with speech, and 16% [13, 20] a reading with conversation | Only the passages of two readings are matched |

No sentence on Progress says that a voice is getting better. The three ordered percentages and the
height of the last dot against the first can still be read that way.

- **Percentages.** They covered a real gain of half a semitone in 6 of 912 carryover summaries and in
  no retention summary, so a rise in them was almost never a gain.
- **First and last dots.** On All, the last pitch recording was visibly higher than the first with no
  gain in 9% [6, 12] of views, lower with no loss in 61% [54, 67], and not higher after a real gain in
  51% [42, 61]. The first and last dots usually hold different exercises. For resonance, 47% [41, 53]
  were higher with no gain. False setup changes also cut the line into pieces.
- **Tracking only.** The axis stretches to the values, so an unchanged voice always covers 83% of the
  chart's height. With a band, its pitch covers 23%.
- **Statements that held.** The resonance scale's variation note was exceeded by an unchanged voice in
  3.5% of cases. Blind ear ratings gave 3 of 3 to random raters in 13%, which is chance.

## Rules tried

The first two rows ran the study on a changed copy of the page, which is not part of this folder.

| Rule | Effect in the same simulated year |
| --- | --- |
| A noise or signal-to-noise difference starts a new setup only against most readings since the last change; one difference in microphone, sample rate or bandwidth is still enough | Years with a false change at 2 dB: 93% to 0%; at 3 dB: 100% to 19%. A room 20 dB noisier was found within three recordings in 99.5% of years. At 4 dB the rule still fails in most years. In the shipped page with this rule, 45 of 200 learners saw a false change, down from all 200 |
| Free practice is compared by its band alone, without the exercise anchor | With the setup rule as well, "too few comparable days" fell from 86% to 15% of Blind retention summaries. Carryover is scored against the anchor and stayed withheld in 77% |
| Compare weekly readings only, the first four against the last four | False pitch rises on All: 4% [3, 6]; hidden gains 9% [6, 13]. Resonance still rose falsely in 25% [20, 30] |
| Compare the first six and last six days of Blind free practice | 9% [2, 18] rose 10 points with no gain, and none of 28 real gains was missed |

## Limits

- False setup changes depend on the assumed room and level spread. At 1 dB there are none. At 3 dB a
  learner has 26 a year, or 14 if no hum or glide leaves enough silence to measure its levels.
- "Too few comparable days" depends on the schedule. Free practice every day returns to earlier
  anchors often enough to get percentages, and a saved anchor keeps the key of the exercises that aim
  only at the anchor. The glide, stair, arc and phrase also aim at the lowest and highest recorded
  pitch, so their key changes with a saved anchor too.
- The comparison of first and last dots is a way to read the chart. Progress does not state it.
- Similarity, method changes, uploads with no microphone identifier, Blind summaries with Tracking
  only, and the centimeter unit are not covered.
