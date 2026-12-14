---
title: Resonance
slug: resonance
category: explanation
---

# Resonance

Resonance reflects the size and shape of your vocal tract above the vocal folds. Smaller tract shapes space vocal-tract resonances (formants) farther apart and sound brighter; larger shapes space them closer together and sound darker. A higher larynx or spread lips shorten the tract; a lower larynx or rounded lips lengthen it. Tongue position and the vowel you say change it too.

## Formant dispersion

**Formant dispersion** is the average spacing across your first four formants (F1 to F4) over the whole recording, in {{ formant_dispersion_unit }}. Higher values sound brighter.

| Band | Range |
|---|---|
| Masculine | {{ formant_dispersion_masculine_low }}–{{ formant_dispersion_masculine_high }} {{ formant_dispersion_unit }} |
| Androgynous | {{ formant_dispersion_androgynous_low }}–{{ formant_dispersion_androgynous_high }} {{ formant_dispersion_unit }} |
| Feminine | {{ formant_dispersion_feminine_low }}–{{ formant_dispersion_feminine_high }} {{ formant_dispersion_unit }} |

These bands are approximations from adult vowel data ([What the bands are](/docs/limits#what-the-bands-are)).

## Apparent tract length

In Settings → **Display**, switching **Resonance unit** to **cm** shows the same measurement as apparent tract length in centimeters (shorter is brighter). It is an idealized tube equivalent, not a physical measurement.

## Resonance (F1–F3)

The live gauge in **Practice**, the timeline, **Compare** lanes and saved-take cards show **Resonance (F1–F3)**, half the spacing between F1 and F3. Because it omits F4, it has no band and can differ from the saved recording's **Formant dispersion**.

## Resonance scale

**Resonance scale** compares the harmonics of your voiced speech with an average speaker's, as a ratio (`1.00×` is that average; higher is brighter). It is experimental and has no band. The app withholds it under 3 seconds of voiced speech, below 16 kHz, on sustained vowels or when the match is ambiguous.

## Vowel baseline

In the installed app with transcription, a chosen goal and the [optional phone aligner][aligner], **Your vowel baseline** under **All measurements** tracks how your English vowels shift from your first three compatible readings of the same passage. Changing goals starts a new baseline.

## When it is unreliable

Resonance is skipped below 16 kHz and is less accurate above a median pitch of 200 Hz, when F0 nears F1 or with noise, clipping or video-call compression. Compare recordings of the same passage. Other apps compute resonance differently; see [Numbers differ](/docs/troubleshooting#numbers-differ-from-voice-tools-praat-or-other-apps).

[aligner]: {{ install_page }}#optional-phone-aligner
