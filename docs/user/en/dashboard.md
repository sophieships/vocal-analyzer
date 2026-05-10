---
title: Dashboard walkthrough
slug: dashboard
category: how-to
---

# Dashboard walkthrough

This page is a guided tour of every piece of the web dashboard, in
the order a user normally reads it. For the narrative version, see
[Interpreting your first result](/docs/interpreting-your-first-result);
for per-metric depth, see the **Metric reference** sidebar section.

## The header

At the top of the page:

- **Vocal Analyzer** title on the left.
- **Analyzer / Benchmarks** tabs. The Analyzer tab is the default and
  contains everything this page describes. The Benchmarks tab shows
  regression-test results and is primarily for developers.
- A **status** text readout that shows the current analysis state.
- An **Upload Audio** button that opens a file picker. Drag-and-drop
  onto the page also works.

## The sidebar (left)

The sidebar collapses and expands via the chevron button at its top.
It contains two sections:

### Settings

Analysis overrides, applied to the next upload:

- **Pitch floor / ceiling** — the extraction range for F0. Defaults
  to 75–600 Hz. See [Configuration](/docs/configuration).
- **Formant mode** — whole, per-vowel, or both. See
  [Goal profiles](/docs/profiles) on why whole-recording is the
  continuity anchor.
- **Sibilant analysis** — energy heuristic (default), word-gated, or
  off. See [Sibilants](/docs/sibilants).
- **Speaker reference** — optional; only appears when enrollments
  exist. See [Speaker similarity](/docs/speaker-similarity).
- **Adaptive pitch range / optimize formant ceiling** checkboxes.
  Recommended on unless you have a specific reason to override.
- **Whisper model** — used for transcription. Larger models are more
  accurate but slower on CPU.

### History

Every completed analysis appears as a session here. Click a session
to load it back into the main view. Row actions let you re-run with
current settings, export the saved result JSON, download the original
audio, or delete the session. Sessions persist across browser reloads
until you explicitly delete them. The app currently has no automatic
age-based retention policy; see [Storage and privacy](/docs/storage-privacy).

## The player bar

Directly under the header once an analysis finishes:

- **Play / pause** button.
- **Time display** (current / total).
- **Speed** toggle (1× / 0.75× / 0.5× / etc.).

Playback is in sync with the timeline canvas below.

## The timeline canvas

A multi-track plot of the recording:

- **Waveform** as the background.
- **Pitch track** (F0) overlaid in one colour.
- **Formant tracks** (F1, F2) overlaid in distinct colours.
- **Word segments** from the transcript (when available) as highlight
  bands that light up as playback crosses them.

The canvas scrolls horizontally for long recordings; click anywhere to
seek the player to that time.

## The summary panel

To the right of the timeline (or below it on narrow layouts):

### Gender Perception Spectrum

Two spectrum bars — **Pitch (F0)** and **Formant Dispersion** — with a
diamond indicator and a three-zone band (masculine / androgynous /
feminine). These are the primary cues with reference-band overlays.
See [Pitch](/docs/pitch) and [Formants](/docs/formants).

### Voice Detail (tile grid)

A grid of secondary-metric tiles:

- Pitch family (expressiveness, distribution, range, PDQ, % voiced).
- Resonance family (VTL).
- Quality family (HNR, voice quality with the active rung label,
  CPPS, alpha ratio, Hammarberg index, spectral slope).
- Sibilants (CoG + spread/skewness/kurtosis).
- Optional: speaker similarity.

Each tile shows its label, the formatted value, and an info icon.
Hover or focus the icon to read the tooltip. A commit-21 change adds
a **"Learn more →"** link to each tile that carries the reader into
the relevant reference page.

### Evidence Status

A compact acoustic-evidence card summarizes the evidence tier attached
to the metrics in the current result:

- **Externally anchored** — checked against a gold-standard acoustic
  reference or review-pinned acoustic anchor.
- **Continuity-tested** — tracked against blessed benchmark baselines.
- **Descriptive only** — useful context without an external anchor.
- **Experimental** — opt-in or early-stage tracking cue.

These labels describe benchmark support for the measurement, not whether
the recording will be perceived a certain way.

### Vowel Space (F1 × F2)

A scatter plot of detected vowel segments on F1 × F2 axes, with vowel-
class labels. Visible only when transcription found enough vowels.

### Per-Vowel Resonance

Bar chart of per-vowel F1/F2/F3 medians. Visible only when the per-
vowel aggregate is populated.

### Detailed Measurements

A definition-list of raw per-frame measurements: F1 / F2 / F3 / F4
medians, formant ceiling, voiced-frame count, duration, sample rate.
Use this card when you want to sanity-check the extraction against
numbers you know.

## Measurement warnings

Red or yellow tiles at the top of the summary panel:

- **Sample rate below 16 kHz** — the voice-quality / formant pipeline
  is skipped for this recording.
- **High-F0 Burg instability** — formant estimates should be read
  cautiously.
- **Source-filter coupling** — F0 is close to F1.
- **Low SNR** — noisy recording; HNR and voice quality most affected.
- **High-F0 suppression** — raw H1-H2 is suppressed above 175 Hz; see
  [Voice quality](/docs/voice-quality).
- **Insufficient usable formants** — could not aggregate reliable
  whole-recording formants.
- **Correction failed** — voice-quality correction pipeline could not
  complete; the ladder fell back a rung.

The full list and plain-language explanations live in
[Methodology](/docs/methodology).

## Confidence badges

Tiles with non-default confidence display a small badge:

- **High** (omitted; no badge).
- **Moderate** — reported with the measurement but with a reason
  visible on hover.
- **Low** — reported with an explicit "read with caution" framing.
- **Unavailable** — the measurement could not be computed reliably
  for this recording; no value is shown.

Evidence-status badges may appear alongside confidence badges. Confidence
describes this recording's measurement quality; evidence status describes the
metric's broader acoustic benchmark support.

## Comparing across sessions

- Click any session in the sidebar history to load it.
- Use **Rerun** from a session's context menu to analyse the same
  audio with different settings. The original session is preserved.
- Benchmark continuity is anchored to **whole-recording** formant
  mode; switching modes mid-series changes the aggregation, not the
  voice. See [Methodology](/docs/methodology).
