---
title: Troubleshooting
slug: troubleshooting
category: reference
---

# Troubleshooting

## Microphone will not start

Browsers allow microphone access only on `https://` pages or `http://localhost` and `http://127.0.0.1`. Opening an installed server over plain `http://` from another device blocks the microphone. If you blocked the microphone earlier, the page in **Practice** lists the steps to allow it in your browser. Check too that your operating system allows the browser to use the microphone and that no call or recording app is holding it.

## Pitch jumps an octave or looks wrong

Creaky voice, background hum and very quiet speech can make the pitch tracker lock onto half or double your actual pitch. Record again closer to the microphone in a quieter room. If pitch still reads about half, raise **Pitch floor** in Settings → **Analysis defaults** above the wrong value; if it reads double, lower **Pitch ceiling** below it. Then press **Re-analyze** on the recording. At the default limits (75 and 600 Hz) the app fits the range to your voice. Once you change either, pitch outside your limits is not found, so set them back afterward.

## Pitch is in one band and resonance in another

Pitch comes from your vocal folds and resonance from the shape of your throat and mouth. They move independently, so sitting in different bands is common and not an error.

## Resonance, voice quality or sibilants are missing

**Formant dispersion**, **Voice quality H1\*** and **Sibilant CoG** require a sample rate of at least 16 kHz. Phone-call recordings are often saved at 8 kHz and skip them. **Resonance scale** also requires at least 3 seconds of varied connected speech and is withheld on sustained vowels. **Sibilant CoG** is skipped when **Sibilant analysis** is **Off**, or **Word-gated** without a transcript.

## Numbers differ from Voice Tools, Praat or other apps

Different apps use different algorithms, formant ceilings and averaging methods. Vocal Analyzer reports median pitch across voiced frames rather than a mean, resamples to 16 kHz and measures whole-recording formant dispersion. Compare numbers over time inside one app rather than matching raw values across tools.

## Why there is no loudness number

Microphones, gain settings and distance change recorded level far more than your voice does: doubling your distance from the microphone drops the level by about 6 dB. Without a calibrated microphone at a fixed distance, a decibel reading cannot tell you how loudly you spoke, so the app does not show one.

## Tracking voice changes on hormone therapy

Testosterone lowers pitch over months, with wide variation between people: pooling 8 studies, an estimated 21% of participants had not reached 131 Hz or lower after a year ([Ziegler 2018](/docs/sources#ziegler-2018)). Estrogen has not been associated with measurable voice changes, so feminizing changes need training or surgery ([Coleman 2022](/docs/sources#coleman-2022)). Record the same passage at a steady interval ([How often](/docs/progress#how-often)) and follow the trend. Changing your bands leaves saved numbers as they are.

## Browser storage is full

Export a `.vab` backup in Settings → **Storage and backup**, then delete recordings you no longer need in **Recordings**. Keep the file: restoring it on this device skips the ones you deleted, but another browser or device can restore them.
