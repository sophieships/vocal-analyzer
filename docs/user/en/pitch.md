---
title: Pitch
slug: pitch
category: explanation
---

# Pitch

## In brief

- Pitch is how fast your vocal folds vibrate, measured as fundamental frequency (F0) in Hz. The **Pitch** family reports its middle value, how much it moves and how much of the recording is voiced.
- It moves with the pitch you speak at and with how much you vary it. Of all the measurements, it changes least with the microphone and room ([Record a good sample](/docs/recording)).
- It is the cue with the most evidence behind it, and still accounts for less than half of how listeners judge gender; see [What listeners respond to](/docs/limits#what-listeners-respond-to).

## What you see

By default the app tracks pitch twice: first across a wide range, then within a range fitted to your own typical pitch, a method from [De Looze 2008](/docs/sources#de-looze-2008). If you set your own **Pitch range** under Settings → **Analysis defaults**, it makes one pass with exactly that range.

### Median F0

The middle of your pitch values over the voiced parts of the recording. It is Studio's **Median pitch** key number and the marker on the pitch row of the **Perception spectrum**. The caption says how far it is from your target band, for example **in your target band** or **12 Hz below target**.

### Expressiveness

How much your pitch moves around its median, as a standard deviation in semitones. Semitones are used because the same step in semitones sounds like the same change in pitch whether your voice is low or high, while the same step in Hz does not ([Pépiot 2014](/docs/sources#pepiot-2014)). The caption compares it with your expressiveness target. The default target is the same for every profile: a broad range for following your own change, not a gendered or clinical reference.

### Distribution

Three values: the 5th percentile, the median and the 95th percentile of your pitch, with the spread of the middle half (**IQR**) in the caption. A narrow spread means your pitch stays close to one level.

### Pitch range

The lowest and highest pitch found in the recording. A single creaky or squeaky moment can set either end, so **Distribution** is the steadier view.

### Dynamism (PDQ)

The standard deviation of your pitch divided by its mean, both in Hz. Like **Expressiveness** it measures variation, on a scale that doesn't depend on how high your voice is.

### % Voiced

The share of the recording in which the app found a pitch. Pauses, silence before and after you speak, and whispered or unvoiced sounds lower it.

### F0 / tilt coherence

This cell compares two positions: where your median pitch sits across the profile's pitch bands, and where your H1–H2 voice-quality value sits across the profile's tilt bands, each from the bottom of the masculine band to the top of the feminine band. **matched** means the two positions are close, **divergent** means they are far apart and **neutral** is in between; the number in brackets runs from 0 (furthest apart) to 1 (same position). Two values near the middle of their bands are therefore matched. Coherence is the project's own measure, and no study links it to how listeners hear a voice. It changes when you change your profile, and it is missing when there is no H1–H2 value (see [Voice quality H1*](/docs/voice-quality#the-preferred-metric-ladder)) or the profile has no bands.

## Reference bands

The **Perception spectrum** places your median pitch against these bands, in {{ pitch_unit }}:

| Band | From | To |
|---|---|---|
| Masculine | {{ pitch_masculine_low }} | {{ pitch_masculine_high }} |
| Androgynous | {{ pitch_androgynous_low }} | {{ pitch_androgynous_high }} |
| Feminine | {{ pitch_feminine_low }} | {{ pitch_feminine_high }} |

The edges are approximate. Published studies place the region where listeners stop reliably hearing a voice as male or female somewhere between about 145 and 175 Hz, and the lowest average pitch reported as heard as female ranges from 155 to 180 Hz depending on the study ([Davies 2015](/docs/sources#davies-2015); [Gelfer 2013](/docs/sources#gelfer-2013); [Wolfe 1990](/docs/sources#wolfe-1990); [Schwarz 2023](/docs/sources#schwarz-2023)). The app's androgynous band sits inside every published region but is narrower than any of them, so a median a little above it can still fall in a region where listeners disagree. The bands have not been tested with listeners; see [Reference bands, not targets](/docs/limits#reference-bands-not-targets).

## When it's unreliable

- **Creak or falsetto.** Stretches far below or above your usual pitch can fall outside the fitted range and be missed, or be counted at the wrong octave. They also inflate **Pitch range**, **Expressiveness** and **Dynamism (PDQ)**.
- **A custom pitch range.** Setting **Pitch range** turns off the fitted second pass; pitch outside your range is not found.
- **Little voicing.** The app analyzes any recording over one second with some voiced sound, but a median from a few seconds of voicing is less stable. Compare recordings of similar length and content; see [Track progress](/docs/progress#compare-like-with-like).
