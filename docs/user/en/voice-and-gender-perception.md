---
title: Voice and gender perception
slug: voice-and-gender-perception
category: explanation
---

# Voice and gender perception

This page is the background explanation layer under everything else in
these docs. It summarises *why* the cues Vocal Analyzer measures matter
perceptually, how they relate to each other, and which of them are
strong vs weak predictors of listener judgement. The per-metric
reference pages (pitch, formants, voice quality, etc.) treat the same
material in depth; this page is the map.

## What "gendered voice" means here

When researchers talk about gender perception in voice, they mean one
specific thing: the judgement a listener makes about the apparent
gender of an unknown speaker based on acoustic input alone. That is a
perception, not a property of the speaker — listeners differ, and
self-perception and listener perception are independent dimensions
(Dacakis et al. 2017).

Vocal Analyzer works at the acoustic layer. It measures cues that
listeners are known to use. It does **not** decide whether a voice
sounds any particular way to any particular listener, and it never
equates an acoustic measurement with a speaker's gender, identity, or
self-perception.

## The cue hierarchy

Research on listener judgement generally ranks the cues this way:

1. **Pitch (fundamental frequency, F0).** The dominant single cue.
   Leung et al. (2018) report that F0 accounts for roughly 42% of
   listener-judgement variance in their English-corpus study. Gelfer
   & Bennett (2013), Davies et al. (2015), and Holmberg et al. (2010)
   calibrate the boundary region around 155–165 Hz where listeners
   stop confidently classifying voices as either masculine or
   feminine.
2. **Resonance / formant patterns.** Formant frequencies reflect the
   acoustic resonances of the vocal tract. Shorter tracts shift
   formants up; longer tracts shift them down. This cue family is
   perceptually salient but has weaker direct validation than F0
   (Pisanski & Rendall 2011). In Vocal Analyzer this shows up as
   individual formant values (F1, F2, F3, F4 medians), a whole-
   recording formant-dispersion resonance proxy, and per-vowel
   aggregates.
3. **Voice quality.** Spectral tilt (H1-H2 and its corrections), CPPS,
   and the LTAS complements (alpha ratio, Hammarberg index, spectral
   slope) describe whether a voice sounds breathy, pressed, or
   neutral. These cues correlate with listener judgements but more
   weakly than F0 or resonance, and their measurement is sensitive to
   F0 above ~175 Hz (Klatt & Klatt 1990; Iseli & Alwan 2004). Vocal
   Analyzer treats voice quality descriptively, without a gender
   band overlay.
4. **Prosody and intonation contour.** Pitch variability (expressed as
   standard deviation in semitones, per Pépiot 2014), pitch dynamism
   quotient, and pitch range. Weaker single-cue predictor than F0
   median, but part of the perceptual picture.
5. **Sibilants.** `/s/`-spectrum shape (CoG, spread, skewness,
   kurtosis) has been discussed as a gendered cue in some
   studies. Vocal Analyzer reports it at moderate confidence because
   the detector is heuristic and the acoustic shape is sensitive to
   the recording chain.

Everything below F0 is an *additional* cue, not a replacement: a voice
with a feminine F0 median but masculine formants typically lands in
the perceptual overlap zone, and listeners disagree more about it.

## Reference bands, not targets

The bands Vocal Analyzer overlays on pitch and resonance are
*reference bands*: they describe published central tendencies for
perceived-masculine and perceived-feminine adult English speech. They
are **not** clinical cutoffs:

- They are population overlays, not validated predictors of individual
  listener judgement.
- They describe English adult speech specifically. Other languages —
  especially tonal languages — will not overlay cleanly.
- They are informational. Two voices with identical pitch medians can
  land very differently with real listeners because F0 is one of
  several cues.

For the exact boundaries used in the app, see
[Pitch](/docs/pitch) and [Formants](/docs/formants).

## The descriptive framing

Vocal Analyzer deliberately frames every result descriptively:

- **Every metric is a measurement**, not a judgement.
- **Every band is an overlay**, not a verdict.
- **Every confidence badge** explains why a metric's claim is softer
  in this recording than it would be in ideal conditions.
- **Every warning** names a specific recording condition that degrades
  extraction, not a speaker trait.

That framing exists because the research literature itself is
descriptive. Published acoustic studies correlate cues with listener
judgement; they do not prescribe target values for individual
speakers. If you are doing active voice training, a voice teacher
can translate those measurements into next steps — the app cannot.
See [Beyond the tool](/docs/further-reading).

## Further reading, in order of depth

- [Pitch](/docs/pitch) — the primary cue, strongest perceptual
  validation.
- [Formants](/docs/formants) — resonance and the dispersion-based
  size proxy.
- [Voice quality](/docs/voice-quality) — the preferred-metric ladder
  and why it exists.
- [HNR](/docs/hnr) — voice-clarity cue, no gender bands.
- [Coherence](/docs/coherence) — when different cues agree.
- [Methodology](/docs/methodology) — confidence, warnings, limits.

## References

- Leung, Y., Oates, J., & Chan, S. P. (2018). Voice, articulation,
  and prosody contribute to listener perceptions of speaker gender.
  *Journal of Speech, Language, and Hearing Research* 61(2), 266–280.
- Gelfer, M. P., & Bennett, Q. E. (2013). Speaking fundamental
  frequency and vowel formant frequencies: effects on perception of
  gender. *Journal of Voice* 27(5), 556–566.
- Davies, S., Papp, V. G., & Antoni, C. (2015). Voice and
  communication change for gender nonconforming individuals:
  giving voice to the person inside. *International Journal of
  Transgenderism* 16(3), 117–159.
- Holmberg, E. B., Oates, J., Dacakis, G., & Grant, C. (2010).
  Phonetograms, aerodynamic measurements, self-evaluations, and
  auditory perceptual ratings of biologically female voices
  converted to male. *Journal of Voice* 24(5), 511–522.
- Pisanski, K., & Rendall, D. (2011). The prioritization of voice
  fundamental frequency or formants in listeners' assessments of
  speaker size, masculinity, and attractiveness. *The Journal of the
  Acoustical Society of America* 129(4), 2201–2212.
- Pépiot, E. (2014). Male and female speech: a study of mean F0, F0
  range, phonation type and speech rate in Parisian French and
  American English speakers. *Speech Prosody 2014*.
- Klatt, D. H., & Klatt, L. C. (1990). Analysis, synthesis, and
  perception of voice quality variations among female and male
  talkers. *The Journal of the Acoustical Society of America* 87(2),
  820–857.
- Iseli, M., & Alwan, A. (2004). An improved correction formula for
  the estimation of harmonic magnitudes and its application to open
  quotient estimation. *ICASSP 2004*.
- Dacakis, G., Oates, J. M., & Douglas, J. M. (2017). Beyond voice:
  perceptions of gender in male-to-female transsexuals. *International
  Journal of Transgenderism* 18(1), 43–54.
