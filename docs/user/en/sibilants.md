---
title: Sibilants
slug: sibilants
category: reference
---

# Sibilants

Sibilants are the `/s/`- and `/z/`-like high-frequency fricative
sounds. Their acoustic shape — specifically where the high-frequency
energy concentrates and how broadly it spreads — has been discussed
in the voice-training literature as a perceptually gendered cue. Vocal
Analyzer reports a set of sibilant-spectrum summaries when the
heuristic detector finds enough fricative-like energy in the recording.

> **Caveat:** The sibilant detector is a **heuristic**, not phone-
> level segmentation. Confidence on sibilant tiles is capped at
> **moderate** even in ideal recording conditions because the
> detector cannot distinguish `/s/` from similar high-frequency
> fricatives (`/ʃ/`, noise bursts, some affricates) reliably.

## Reported values

When sibilant segments are detected, four tiles appear in the
dashboard's Voice Detail card:

### Center of gravity

The **spectral center of gravity (CoG)** in Hz. Higher values indicate
energy concentrated toward higher frequencies; lower values indicate a
more "muffled" fricative spectrum. Typical `/s/` CoG in clean
recordings of English speech sits above 5 kHz.

### Spread

Spectral spread around the CoG, in Hz. A broader spread corresponds to
a less concentrated fricative spectrum — the fricative has energy
across a wider frequency range.

### Skewness

A dimensionless measure of asymmetry in the sibilant spectrum. Near
zero means approximately symmetric around the CoG; positive skew
means energy trails toward higher frequencies, negative toward lower.

### Kurtosis

A dimensionless measure of how peaked or flat the fricative spectrum
is. Higher values mean a sharper, more concentrated peak.

## Detector details

The sibilant detector works on high-frequency energy above roughly
4.5 kHz, looking for segments with a characteristic spectral shape
consistent with `/s/`-like frication. Because the detector does not
use transcription to localise phones, it will:

- **Miss** sibilants recorded at low sample rates where the 4.5 kHz
  floor sits close to the Nyquist ceiling.
- **Detect** non-sibilant high-frequency content (tongue clicks,
  breath noise bursts, some plosive releases) and mix it into the
  aggregate.
- **Vary** heavily with microphone quality and room acoustics — the
  detector's idea of a "sibilant-like" spectrum is sensitive to the
  recording chain.

## Why no gender bands

Published acoustic sex differences for sibilant CoG exist, but are
small relative to the speaker-to-speaker and recording-chain
variability Vocal Analyzer sees in practice. Given the moderate-
confidence framing of the detector, a band overlay would imply
more precision than the measurement actually has. Sibilants are
reported as descriptive cues only.

## Turning sibilant analysis off

The sidebar **Sibilant analysis** setting accepts two values:

- **Energy heuristic** (default) — runs the detector and reports the
  four tiles when enough sibilant-like segments are found.
- **Off** — skips the detector entirely. Useful for recordings where
  the high-frequency spectrum is dominated by noise or music and the
  detector produces misleading values.

## Caveats

- **Sample rate.** Below 16 kHz the whole voice-quality pipeline is
  skipped; sibilants follow the same rule because the 4.5 kHz floor
  sits too close to the Nyquist ceiling to be reliable.
- **Short recordings.** A handful of detected segments is not enough
  to produce a stable CoG. The segment count is reported as part of
  the tile's tooltip.
- **Lossy compression** (especially MP3 at low bitrates) can remove
  the high-frequency content the detector depends on.

## References

- Fuchs, S., & Toda, M. (2010). Do differences in male versus female
  `/s/` reflect biological or sociophonetic factors? In Fuchs et al.
  (eds.), *Turbulent Sounds: An Interdisciplinary Guide*. De Gruyter
  Mouton.
- Munson, B., McDonald, E. C., DeBoe, N. L., & White, A. R. (2006).
  The acoustic and perceptual bases of judgments of women and men's
  sexual orientation from read speech. *Journal of Phonetics* 34(2),
  202–240.
