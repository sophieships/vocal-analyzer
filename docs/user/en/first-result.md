---
title: Read your result
slug: first-result
category: getting-started
---

# Read your result

A saved recording opens with three scales:

- **Pitch** is your median speaking pitch in Hz ([Pitch](/docs/pitch#median-f0)).
- **Resonance** is whole-recording formant dispersion in Hz, or apparent tract length in cm if you switch **Resonance unit** in Settings → **Display** ([Resonance](/docs/resonance#formant-dispersion)).
- **Expressiveness** is how much your pitch moves in semitones ([Pitch](/docs/pitch#expressiveness)).

With a reference profile, each scale shows where your number sits: **inside your band**, **at the edge of your band** (pitch and expressiveness), **near your band** (within 1 semitone for pitch or 0.5 semitone for resonance and expressiveness) or a distance **under your band** or **over your band**. Low-confidence readings show a hollow dot, **Lower confidence** and "about" before the distance.

## Recording quality

When conditions limit accuracy, **Recording quality** shows one of these messages:

- **Recording appears noisy**: pitch is the most reliable number unless it [jumps an octave](/docs/troubleshooting#pitch-jumps-an-octave-or-looks-wrong), resonance is less so and voice-quality values, including **HNR, clarity**, are most likely off. Record closer to the microphone in a quieter room.
- **Recording appears clipped**: read resonance and voice-quality values with caution. Lower the input level or move back from the microphone.
- **Sample rate is below 16 kHz**: resonance, **Voice quality H1\*** and sibilants are skipped.
- **Recording lacks high frequencies**: resonance is less reliable. Calls and some Bluetooth headsets remove them.
- **High pitch makes formant tracking less accurate** (median pitch above 200 Hz): read resonance as approximate. There is nothing to fix.

## Correcting transcript words

Only the installed app makes transcripts. Click a word to edit it (on a touch screen, tap **Edit** first, then **Done**). Edits save automatically. Then press **Re-analyze with your words** to update per-vowel formants and, if you use them, word-gated sibilants.
