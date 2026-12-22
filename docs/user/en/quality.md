---
title: Voice quality
slug: quality
category: explanation
---

# Voice quality

These measurements describe clarity, breathiness, sibilant sharpness and similarity to a reference voice. None carry gender reference bands.

## HNR, clarity

**HNR, clarity** (harmonics-to-noise ratio, in dB) measures how much of your voiced sound is regular vibration rather than noise. Higher values mean a clearer tone; breathiness, roughness, creak and room noise lower it.

## CPPS

**CPPS** (smoothed cepstral peak prominence, in dB) measures how strongly the repeating pattern of your voice stands out across connected speech. Higher values mean clearer voicing; breathier voices read lower. CPPS searches for pitch between 60 and 330 Hz, so a median pitch above 330 Hz gives a misleading value. It also changes with microphone and room noise ([Awan 2025](/docs/sources#awan-2025)).

## Voice quality H1*

**Voice quality H1\*** compares the first harmonic with a higher part of the spectrum, in dB: formant-corrected H1\*–A3\* if available, then corrected H1\*–H2\*, then uncorrected H1–H2 below 175 Hz. Higher values often go with a lighter or breathier voice; lower values with a heavier or more pressed voice. Above a median pitch of 175 Hz, it depends more on the vowel and is less certain ([Iseli 2007](/docs/sources#iseli-2007)). It is skipped below 16 kHz.

## Voice quality, estimated

**Voice quality, estimated** predicts on a 0–100 scale how clinicians might rate overall voice-quality severity, where 0 means nothing unusual to hear. It is typically off by more than 10 points, is not about gender and is not a diagnosis.

## Sibilant CoG

**Sibilant CoG** (center of gravity, in Hz) is the average frequency of the hiss in /s/-like sounds; higher sounds sharper. In Settings → **Analysis defaults**, **Sibilant analysis** finds these sounds by their energy; you can switch it to **Word-gated**, which uses the transcript to find them (installed app), or to **Off** for noisy or compressed audio. It is sensitive to microphone placement and compression and is skipped below 16 kHz.

## Speaker similarity

**Speaker similarity** measures how alike two recordings sound to a speaker-recognition model (1 is identical; higher is more alike). It is not a gender score and cannot verify identity. A different microphone or room lowers it too. It needs an optional model: in the browser version, install **Speaker similarity model** in Settings → **Analyzer**; in the installed app, [download it once][model]. After two recordings, **Progress** plots **Similarity** against the earliest recording analyzed with the model.

[model]: {{ install_page }}#speaker-similarity-model
