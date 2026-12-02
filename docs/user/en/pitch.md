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

The middle of your pitch values over the voiced parts of the recording. It is the number on the **Pitch** scale at the top of a reading in **Recordings**. The caption says how far it is from your band, for example **inside your band**, **near your band, 5 Hz under** or **46 Hz under your band**. Near means within about a semitone of the band: 155.7 to 165 Hz under a 165–255 Hz band, 255 to 270 Hz over it.

### Expressiveness

How much your pitch moves around its median, as a standard deviation in semitones. Semitones are used because the same step in semitones sounds like the same change in pitch whether your voice is low or high, while the same step in Hz does not ([Pépiot 2014](/docs/sources#pepiot-2014)). The caption compares it with your expressiveness band. The default band is the same for every profile: a broad range for following your own change, not a gendered or clinical reference.

### Distribution

Three values: the 5th percentile, the median and the 95th percentile of your pitch, with the spread of the middle half (**IQR**) in the caption. A narrow spread means your pitch stays close to one level.

### Pitch range

The gap in Hz between the 5th and 95th percentiles of voiced pitch. The app uses NumPy's linear interpolation between sorted voiced frames, then subtracts the two percentiles before rounding. **Distribution** shows those endpoints and the median. The minimum and maximum pitch are the lowest and highest individual voiced frames.

Older saved readings used the gap between the lowest and highest voiced frames. Compare flags readings made with different range methods.

### Relative pitch variation

The standard deviation of your pitch divided by its mean, both in Hz. Like **Expressiveness** it measures variation, on a scale that doesn't depend on how high your voice is.

### % Voiced

The share of the recording in which the app found a pitch. Pauses, silence before and after you speak, and whispered or unvoiced sounds lower it.

### F0 / tilt coherence

This cell compares two positions: where your median pitch sits across the reference pitch ranges, and where your H1–H2 voice-quality value sits across the reference tilt ranges, each from the bottom of the masculine band to the top of the feminine band. **matched** means the two positions are close, **divergent** means they are far apart and **neutral** is in between; the number in brackets runs from 0 (furthest apart) to 1 (same position). Two values near the middle of their bands are therefore matched. Coherence is the project's own measure, and no study links it to how listeners hear a voice. Every profile, **Tracking only** included, uses the same reference ranges for it, so changing your profile or your bands doesn't change it. It is missing when there is no H1–H2 value (see [Voice quality H1*](/docs/quality#voice-quality-h1)).

## Reference bands

The app's reference bands for pitch, in {{ pitch_unit }}:

| Band | From | To |
|---|---|---|
| Masculine | {{ pitch_masculine_low }} | {{ pitch_masculine_high }} |
| Androgynous | {{ pitch_androgynous_low }} | {{ pitch_androgynous_high }} |
| Feminine | {{ pitch_feminine_low }} | {{ pitch_feminine_high }} |

The masculine and feminine bands are typical speaking-pitch ranges of adult men and women. The androgynous band is the range a clinical review gives as gender-neutral ([Davies 2015](/docs/sources#davies-2015)). It overlaps the other two, and no study measured it as the range listeners hear as androgynous.

The edges are approximate. A clinical review gives about 145–175 Hz as a gender-neutral range, and the lowest average pitch reported as heard as female ranges from 155 to 180 Hz depending on the study ([Davies 2015](/docs/sources#davies-2015); [Wolfe 1990](/docs/sources#wolfe-1990)). In one listener study, formants mattered most between 145 and 165 Hz ([Gelfer 2013](/docs/sources#gelfer-2013)). The often-quoted 145–165 Hz ambiguous range ([Schwarz 2023](/docs/sources#schwarz-2023)) was first taken from the overlap between measured male and female pitch ranges, and its authors later found that the range in which listeners disagree is wider ([Dacakis 2007](/docs/sources#dacakis-2007)). The bands have not been tested with listeners; see [Reference bands, not targets](/docs/limits#reference-bands-not-targets).

### Androgynous reference profile

The **Androgynous reference** profile's pitch band is {{ pitch_target_androgynous_low }}–{{ pitch_target_androgynous_high }} Hz. A clinical review gives this range as gender-neutral ([Davies 2015](/docs/sources#davies-2015)). It is a convention: the review cites no listener test for it. Listener studies found that how a voice is heard depends on more than pitch: in one, formants mattered most between 145 and 165 Hz ([Gelfer 2013](/docs/sources#gelfer-2013)), shifting pitch and formants together changed the perceived sex of most resynthesized sentences while shifting either one alone usually did not ([Hillenbrand 2009](/docs/sources#hillenbrand-2009)), and resonance and articulation were linked to listeners' judgments alongside pitch ([Leung 2018](/docs/sources#leung-2018)). It is the androgynous band above. Your band can be any range you choose; see [Set your goal](/docs/goal).

Source: clinical guidance and listener studies of mostly cisgender and trans-feminine speakers. The range has not been tested with nonbinary speakers or as a target.

## When it's unreliable

- **Creak or falsetto.** Stretches far below or above your usual pitch can fall outside the fitted range and be missed, or be counted at the wrong octave. They can widen **Pitch range** when they contribute enough voiced frames to shift a percentile. They can also raise **Expressiveness** and **Relative pitch variation**.
- **A custom pitch range.** Setting **Pitch range** turns off the fitted second pass; pitch outside your range is not found.
- **Little voicing.** The app analyzes any recording over one second with some voiced sound, but a median from a few seconds of voicing is less stable. Compare recordings of similar length and content; see [Track progress](/docs/progress#compare-like-with-like).
