---
title: Resonance
slug: resonance
category: explanation
---

# Resonance

## In brief

- Resonance is measured from the formants, the frequencies your vocal tract amplifies. The **Resonance** family's main number is **Formant dispersion**: how far apart the formants are, in Hz. Higher dispersion means a shorter apparent vocal tract and a brighter sound.
- It moves with the length and shape of your vocal tract, for example larynx height, tongue position and lip rounding, and with which vowels you say.
- Its bands rest on weaker evidence than the pitch bands, and it gets less reliable as your pitch rises. Use it to follow a trend over several recordings.

## What you see

Formants are tracked over the whole recording and summarised from the voiced moments. The app tries several settings for the highest formant frequency it looks for and keeps the one that tracks your formants most steadily.

### Formant dispersion

The spacing between neighbouring formants, estimated by fitting a straight line through F1 to F4 ([Reby 2003](/docs/sources#reby-2003); [Fitch 1997](/docs/sources#fitch-1997)). It is the number on the **Resonance** scale at the top of a report in **Recordings**. The caption reads **primary resonance metric**, followed by how far it is from your target band when you have one. It needs at least three formants; otherwise the cell is missing.

### Resonance (F1–F3)

The resonance lane of the **Timeline** and of **Compare** shows **Resonance (F1–F3)**: half the distance from F1 to F3 at each moment, drawn where all three formants were found in order. It leaves out F4, so it can differ from the **Resonance** number above, which fits a line through F1 to F4 over the whole recording. When **Resonance unit** is **cm**, it is shown in cm like the other resonance values.

### Vocal tract length

The same number converted to centimetres: the speed of sound divided by twice the dispersion. It always moves opposite to dispersion and adds no new information; a shorter length is the same as a higher dispersion. **Resonance unit** in Settings shows resonance this way across the app; see [Set your goal](/docs/goal#resonance-in-hz-or-cm). Values above 25 cm are discarded together with the dispersion, because a human vocal tract is not that long.

### Formant medians

**F1 median**, **F2 median**, **F3 median** and **F4 median** are the middle values of each formant over the voiced moments. F1 changes most with how open your mouth is, F2 with how far forward your tongue is, and both change from vowel to vowel. F3 and F4 are the least stable, especially at a high pitch. An F1, F2 or F3 that couldn't be tracked at all shows **0 Hz**.

### Formant ceiling

The highest formant frequency the tracker looked for in this recording. It is a setting the app chose for you, not a measurement of your voice.

### Per-vowel coverage

With **Formant mode** set to **Both** in Settings, the app also finds vowels in the recording, groups them by vowel and measures each group. The cell shows how many vowel segments and vowel classes it found, and a stability score from 0 to 1 (higher is steadier). The **Vowel space · F1 × F2** and **Per-vowel resonance · F2** charts draw these groups. The vowel classes are English, loosely based on a standard American English vowel set ([Hillenbrand 1995](/docs/sources#hillenbrand-1995)). If a recording of 3 seconds or more has fewer than three different vowel classes, treat the per-vowel numbers as a rough guide.

### Whole recording and per vowel

**Formant dispersion** is always measured over the whole recording, also when per-vowel numbers exist. The whole-recording value is what the **Progress** trend, **Compare** and older recordings use, so it stays comparable over time; the per-vowel numbers add detail and never replace it.

## Reference bands

The app's reference bands for formant dispersion, in {{ formant_dispersion_unit }}:

| Band | From | To |
|---|---|---|
| Masculine | {{ formant_dispersion_masculine_low }} | {{ formant_dispersion_masculine_high }} |
| Androgynous | {{ formant_dispersion_androgynous_low }} | {{ formant_dispersion_androgynous_high }} |
| Feminine | {{ formant_dispersion_feminine_low }} | {{ formant_dispersion_feminine_high }} |

These bands come from the project's own review of published adult ranges, not from listener tests. Resonance is linked to how listeners judge gender, but no study has measured how much ([Leung 2018](/docs/sources#leung-2018)). Listeners in one study relied on formants most when pitch was between 145 and 165 Hz ([Gelfer 2013](/docs/sources#gelfer-2013)). Use the bands to see which way your resonance moves, not as a verdict; see [Reference bands, not targets](/docs/limits#reference-bands-not-targets).

## When it's unreliable

- **High pitch.** Above a median pitch of about 200 Hz, the harmonics are far apart and the formant tracker is less accurate, so the report shows **High pitch makes formant tracking less accurate** under **Recording quality**. Treat resonance as approximate. When your pitch comes close to F1, the estimate is less certain again. This affects exactly the people training towards a higher voice, so compare recordings made at a similar pitch.
- **Sample rate below 16 kHz.** No resonance numbers are measured.
- **Noise, clipping and compression.** Noise and clipping make resonance less certain. Video-call audio shifts the formants even when pitch is unaffected; see [Record a good sample](/docs/recording#no-video-call-audio).
- **Few vowels.** A recording of a single vowel or a few words measures those vowels, not your resonance in general. Read the same passage each time.
- **Live resonance in Practice** uses a different, quicker method and reads higher; see [Practise](/docs/practice#live-numbers-are-not-the-saved-analysis).
