---
title: Resonance
slug: resonance
category: explanation
---

# Resonance

## In brief

- Resonance is measured from the formants, the frequencies your vocal tract amplifies. The **Resonance** family's main number is **Formant dispersion**: how far apart the formants are, in Hz. Higher dispersion corresponds to a brighter sound and a shorter apparent tract length.
- It moves with the length and shape of your vocal tract, for example larynx height, tongue position and lip rounding, and with which vowels you say.
- Its bands rest on weaker evidence than the pitch bands, and it gets less reliable as your pitch rises. Use it to follow a trend over several recordings.

## What you see

Formants are tracked over the whole recording and summarized from the voiced moments. The app tries several settings for the highest formant frequency it looks for and keeps the one that tracks your formants most steadily.

### Formant dispersion

The spacing between neighboring formants, estimated by fitting a straight line through F1 to F4 ([Reby 2003](/docs/sources#reby-2003); [Fitch 1997](/docs/sources#fitch-1997)). It is the number on the **Resonance** scale at the top of a reading in **Recordings**. Its status says how far it is from your band, or reads **no band** when you have none. It needs at least three formants; otherwise the cell is missing.

### Resonance (F1–F3)

**Resonance (F1–F3)** is half the distance from F1 to F3, shown on the live gauge in **Practice**, on the resonance lane of the **Timeline** and **Compare** (where all three formants were found in order) and on saved-take cards. It omits F4, so it can differ from the whole-recording **Resonance** number above, which fits a line through F1 to F4. On the live gauge it uses a quicker streaming estimate; see [Live numbers are not the saved analysis](/docs/practice#live-numbers-are-not-the-saved-analysis). When **Resonance unit** is **cm**, it is shown in cm like the other resonance values.

### Resonance scale

**Resonance scale** is a dimensionless multiplier describing how high or low your vocal-tract frequency scale sits relative to a neutral speaker-average template (`1.00`, where higher values are brighter and lower values are darker). Unlike **Formant dispersion**, it matches harmonic peaks across voiced speech instead of tracking individual formant poles, so it stays useful at higher pitches. It is shown alongside **Formant dispersion** without a reference band; changes between sessions are shown as relative percentage differences (brighter or darker). The app withholds the value when a recording is too short, lacks enough harmonic variety, or has an ambiguous match.

### Apparent tract length

The speed of sound divided by twice the formant spacing gives the length of an idealized tube with that spacing. Higher dispersion gives a shorter apparent tract length. When **Resonance unit** is **cm**, the app converts the whole-recording reading and its band edges by the same rule. See [Set your goal](/docs/goal#resonance-in-hz-or-cm). In a whole-recording reading, an apparent tract length above 25 cm signals unreliable tracking and the app omits both values.

### Formant medians

**F1 median**, **F2 median**, **F3 median** and **F4 median** are the middle values of each formant over the voiced moments. F1 changes most with how open your mouth is, F2 with how far forward your tongue is, and both change from vowel to vowel. F3 and F4 are the least stable, especially at a high pitch. An F1, F2 or F3 that couldn't be tracked at all shows **0 Hz**.

### Formant search limit

The highest formant frequency the tracker looked for in this recording. It is a setting the app chose for you, not a measurement of your voice.

### Per-vowel coverage

With **Formant mode** set to **Both** in Settings, the app also finds vowels in the recording, groups them by vowel and measures each group. The cell shows how many vowel segments and vowel classes it found, and a stability score from 0 to 1 (higher is steadier). The **Vowel space** and **F2 per vowel** charts on **All measurements** draw these groups. The vowel classes are English, loosely based on a standard American English vowel set ([Hillenbrand 1995](/docs/sources#hillenbrand-1995)). If a recording of 3 seconds or more has fewer than three different vowel classes, treat the per-vowel numbers as a rough guide.

### Your vowel baseline

[aligner]: {{ phone_aligner_setup }}

In the installed app, [set up the optional phone aligner][aligner] and choose a goal. Read an English passage in **Phrase, read a line** and save the take. Only words that Whisper heard and that match the passage count.

The browser version can compare readings restored from a backup. It can’t match vowels to the passage in a new recording, so recording the passage there won’t add to your baseline.

Open **All measurements** → **Vowels**. The first three usable readings of the same passage for your goal form your baseline. Each needs at least five measured vowel sounds across three different vowel and stress labels. Use the same formant settings and measurement methods each time. Changing goals starts a new baseline.

Later readings compare vowels that have the same stress in all four readings. Each vowel counts equally. A positive percentage means the first three formants were higher on average.

**Within baseline variation** means the change stayed below your personal repeatability threshold. It depends on the spread of your three readings, with a minimum of about 1.5%. The average uses a wider threshold because several vowels can shift together. Three readings are too few to give a formal confidence interval.

### Whole recording and per vowel

**Formant dispersion** is always measured over the whole recording, also when per-vowel numbers exist. The whole-recording value is what the **Progress** trend, **Compare** and older recordings use, so it stays comparable over time; the per-vowel numbers add detail and never replace it.

## Reference bands

The app's reference bands for formant dispersion, in {{ formant_dispersion_unit }}:

| Band | From | To |
|---|---|---|
| Masculine | {{ formant_dispersion_masculine_low }} | {{ formant_dispersion_masculine_high }} |
| Androgynous | {{ formant_dispersion_androgynous_low }} | {{ formant_dispersion_androgynous_high }} |
| Feminine | {{ formant_dispersion_feminine_low }} | {{ formant_dispersion_feminine_high }} |

These bands come from the project's own review of published adult ranges, not from listener tests. Resonance is linked to how listeners judge gender, but the review gives no pooled figure for how much ([Leung 2018](/docs/sources#leung-2018)). Listeners in one study relied on formants most when pitch was between 145 and 165 Hz ([Gelfer 2013](/docs/sources#gelfer-2013)). Use the bands to see which way your resonance moves, not as a verdict; see [Reference bands, not targets](/docs/limits#reference-bands-not-targets).

## When it's unreliable

- **High pitch.** Above a median pitch of about 200 Hz, the harmonics are far apart and the formant tracker is less accurate, so the reading shows **High pitch makes formant tracking less accurate** under **Recording quality**. Treat resonance as approximate. When your pitch comes close to F1, the estimate is less certain again. This affects exactly the people training toward a higher voice, so compare recordings made at a similar pitch.
- **Sample rate below 16 kHz.** No resonance numbers are measured.
- **Noise, clipping and compression.** Noise and clipping make resonance less certain. Video-call audio shifts the formants even when pitch is unaffected; see [Record a good sample](/docs/recording#no-video-call-audio).
- **Few vowels.** A recording of a single vowel or a few words measures those vowels, not your resonance in general. Read the same passage each time.
- **Live resonance in Practice** uses an experimental streaming method that can differ sharply from the saved reading; see [Practice](/docs/practice#live-numbers-are-not-the-saved-analysis).
