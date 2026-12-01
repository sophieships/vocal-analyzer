---
title: Spectral & sibilants
slug: spectral
category: explanation
---

# Spectral & sibilants

## In brief

- The **Spectral & sibilants** family describes where the energy of your voice lies across frequencies, and the shape of your /s/ and /z/ sounds.
- These numbers move with breathiness and brightness, with your articulation, and strongly with the microphone, the room and compression.
- They have no reference bands; they describe the sound so you can follow your own change.

## What you see

**Alpha ratio**, **Hammarberg** and **Spectral slope** come from the long-term average spectrum: the spectrum of the whole recording averaged together, pauses, breaths and consonants included.

### Alpha ratio

The average level from 1 to 5 kHz minus the average level from 50 Hz to 1 kHz, in dB. Higher values mean more high-frequency energy, which often goes with a brighter, less breathy voice.

### Hammarberg

The strongest level between 0 and 2 kHz minus the strongest level between 2 and 5 kHz, in dB. Higher values mean the low frequencies dominate more.

### Spectral slope

How fast the level falls from 100 Hz to 5 kHz, in dB per octave. More negative values mean the high frequencies are weaker.

The sibilant cells describe the hiss of /s/-like sounds. The app looks for unvoiced stretches with most of their energy between 4 and 8 kHz and a spectrum less flat than background hiss, keeps those that last at least 40 ms and whose center of gravity is 4.5 kHz or higher, which leaves out most "sh", and then measures each stretch between 1 and 8 kHz. Each cell is the median over the stretches found.

### Sibilant CoG

The center of gravity of the hiss, in Hz: its average frequency. Higher values sound sharper.

### Sibilant spread

How widely the hiss's energy is spread around its center of gravity, in Hz.

### Sibilant skewness

Whether the hiss's energy leans toward lower or higher frequencies.

### Sibilant kurtosis

How peaked the hiss's spectrum is. Higher usually means a sharper peak, though energy far from the center raises it too.

## When it's unreliable

- **Microphone, room and compression.** All seven numbers depend on the high frequencies, which differ between microphones and are removed first by lossy compression. Compare recordings made with the same setup; see [Record a good sample](/docs/recording).
- **Sample rate below 16 kHz.** No sibilant numbers are measured. The spectral slope still is; the alpha ratio and the Hammarberg index need a sample rate of at least 10 kHz.
- **Other hiss.** The sibilant detector finds hissy sounds by their energy, so breath noise, clicks and some consonants can be counted, and few sibilants in a recording give less stable values. Under Settings → **Analysis defaults**, **Sibilant analysis** set to **Off** skips it, which suits noisy or compressed recordings.
- The installed app with transcription can also measure only inside words that contain /s/ or /z/ (**Word-gated**), which avoids most of these false finds.
