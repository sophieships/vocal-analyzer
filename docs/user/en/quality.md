---
title: Weight & quality
slug: quality
category: explanation
---

# Weight & quality

## In brief

- The **Weight & quality** family describes how clear, breathy or pressed your voice sounds: how regular each vibration of your vocal folds is and how quickly the harmonics weaken from low to high.
- These numbers move with breathiness, pressed or relaxed phonation, creak, and also with background noise and the microphone, more than pitch does.
- No reference band is drawn for any of them. They are descriptions of the sound, not health checks and not gender scores.

## What you see

### HNR, clarity

The harmonics-to-noise ratio: how much of the voiced sound is regular vibration rather than noise, in dB, averaged over the recording. Higher means a clearer, more periodic voice; breathiness, roughness and creak lower it, and so does background noise. When it can't be measured, the cell shows **unavailable**.

### CPPS

Smoothed cepstral peak prominence, in dB: how strongly the voice's repeating pattern stands out from the rest of the sound. Higher means clearer, more periodic voicing; breathy voices give lower values. CPP was introduced by [Hillenbrand 1994](/docs/sources#hillenbrand-1994) and the smoothed version, CPPS, by [Hillenbrand 1996](/docs/sources#hillenbrand-1996). The app reads it from the whole recording, pauses included, and it changes with the microphone and with background noise ([Awan 2025](/docs/sources#awan-2025)).

### Voice quality H1*

The level of the first harmonic compared with a higher part of the spectrum, in dB, measured at your median pitch. Higher values often go with a breathier voice. The app uses the first of these it can measure: H1*–A3* (first harmonic against the third formant's peak), then H1*–H2* (first against second harmonic), both corrected for the effect of the formants ([Iseli 2004](/docs/sources#iseli-2004)), then the uncorrected H1–H2. The cell's label is the same whichever is used.

### Jitter / Shimmer

Jitter is how much the length of each vibration differs from the next; shimmer is the same for its loudness. Both are percentages. They depend on the pitch being tracked correctly and rise with noise and poor recording, so read them as a description of this recording, not as a measure of voice health.

### Voice quality, estimated

This predicts how expert listeners rate the overall quality of a voice on a 0–100 scale, from a model trained on a published set of rated recordings (PVQD). Its predictions cover voice-quality ratings within that set's recording method only, not gender, and not diagnosis. It is listed under **Not measured** when the recording is too noisy, clipped, shorter than a second or mostly unvoiced (**low signal quality**), when too many of the measurements it uses are missing (**insufficient features**), or when the recording was analyzed with measurement methods the model was not trained on (**model trained on other measurement methods**). If the analyzer retries because the fourth formant (F4) is broad, the four ratings appear under **Not measured** with the reason **model trained on other measurement methods**, even if the analyzer keeps its original fit. A retry for a broad F1, F2 or F3 alone gives eligible ratings the **Experimental** label because only 5 recordings measured that way have a listener rating. The model reads counts such as voiced frames as rates per second, so the length of a recording does not by itself move the rating; the rated recordings last 4–71 seconds.

## When it's unreliable

- **High pitch.** Above a median pitch of 175 Hz the app doesn't use the uncorrected H1–H2; it shows only the corrected values and treats them as less certain, and if neither can be measured, the cell is missing. The 175 Hz line comes from a study of 335 speakers in which, above that pitch, H1*–H2* depended on the vowel rather than on pitch ([Iseli 2007](/docs/sources#iseli-2007)). This affects exactly the people training toward a higher voice.
- **Very high pitch.** CPPS searches for a pitch between 60 and 330 Hz, so a median pitch above 330 Hz gives a misleading value.
- **Noise and clipping.** The reading's **Recording quality** note names voice quality and HNR as the numbers most affected by a noisy recording. Record in a quiet room; see [Record a good sample](/docs/recording).
- **Sample rate below 16 kHz.** **Voice quality H1\*** is not measured; HNR, CPPS, jitter and shimmer still are.
- **Microphone and distance.** Voice-quality numbers change with the microphone and how far it is from your mouth ([Awan 2024](/docs/sources#awan-2024)). Compare recordings made with the same setup.

None of these numbers can tell whether your voice is strained or a technique is safe; see [Practice safely](/docs/practice#practice-safely).
