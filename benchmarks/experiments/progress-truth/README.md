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
speaking level. A run takes a few minutes on four cores.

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
  covers. A line counts as rising or falling when its last dot is at least a twentieth of the
  chart's height from its first. A Blind summary counts as rising or falling at 10 points. A
  statement that data is missing is wrong when the learner has Blind takes of that exercise, on
  one microphone, on at least three days in the range.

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

Two hundred learners, seed 1, 3 dB of room and level spread, 13 visits a learner.

| What Progress says or draws | How often the known year contradicts it | Cause |
| --- | --- | --- |
| "Too few comparable days for a pitch trend" (Blind carryover) | 99% of 6,571; every learner | The comparison key holds the pitch anchor to 0.1 Hz, and the anchor is the median of the newest 100 recordings, so saving a take usually changes it. The rest follow a false setup change |
| "Recording setup changed" on one microphone | all 6,908; every learner | Each reading is compared with every earlier one, so the largest difference grows with the number of recordings |
| Three percentages, "oldest first", 10 points or more higher | 26% of 906 carryover and 31% of 447 retention summaries | Three days of short takes spread that much with no gain |
| "How your expressiveness has moved" | all 480 | The title does not look at the readings; no learner's expressiveness changed |
| "Practice takes show on the pitch view only" | all 23,400 | Saved practice takes are dots on the solid line of every view |
| "Hear one date against another" | 56% of 30,872 pair different kinds of speech | Only reading passages are matched, so a hum can be paired with conversation |

No sentence on Progress says that a voice is getting better. Two things can still be read that way:
the three ordered percentages, and a line whose last dot is higher than its first.

- The ordered percentages carry no information about a gain: they rose by 10 points in 9% of
  carryover summaries for steady gainers and 30% for learners with no change.
- On All, the solid pitch line rose with no gain in 9% of views, fell with no loss in 61%, and hid
  a real gain in 51%. The first exercises aim at 180 Hz until a recording exists, so the first
  dots of a lower voice are high.
- The solid resonance line rose with no gain in 47% of views and fell with no loss in 35%.
- On All, the medians of the first and last four weekly readings gave false pitch rises in 4% of
  views and hid 9% of real gains. Resonance still rose falsely in 25%, so its change needs more
  readings than this.

## Limits

- The rate of false setup changes depends on the assumed room and level spread. At 1 dB there are
  none in a year of 450 recordings, at 2 dB about three, and at 3 dB about thirty.
- Real takes on one day are not independent, and a real learner's schedule is less regular.
- Similarity, method changes, uploads with no microphone identifier, Tracking only summaries and
  the centimeter unit are not covered.
