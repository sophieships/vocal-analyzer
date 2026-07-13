---
title: Configuration
slug: configuration
category: how-to
---

# Configuration

Vocal Analyzer's per-analysis settings live in the **Settings** panel
of the sidebar. Most users never touch them — the defaults are tuned
for typical speech recordings. This page documents what each control
does and when you might want to override it.

## Pitch floor and ceiling

These bound the F0 extraction range for the current analysis. Defaults:

- Pitch floor: **75 Hz**
- Pitch ceiling: **600 Hz**

Override them when:

- You have a **very low-pitched voice** and the default floor is
  cutting off creak frames you want to keep. Drop to 60 Hz.
- You have a **very high-pitched voice** and the default ceiling is
  clipping peaks. Raise to 800 Hz or 1000 Hz.
- You are analysing a **non-speech recording** (sung falsetto, sine
  tones) and the speech-range defaults are wrong.

The analyzer uses a two-pass adaptive algorithm (De Looze & Hirst 2008)
internally, so the initial floor/ceiling mostly sets the outer
envelope for that adaptation. See [Pitch](/docs/pitch).

## Formant mode

- **Whole recording** — one set of F1/F2/F3 medians across every
  voiced frame. The **benchmark-continuity baseline**; see
  [Methodology](/docs/methodology).
- **Per vowel** — per-class aggregates when enough vowel timing is
  available from heuristic detection or aligned vowel intervals.
- **Both** (default) — compute both, render both. Recommended.

## Sibilant analysis

- **Energy heuristic** (default) — run the sibilant detector.
- **Word-gated** — restrict the same detector to transcript words, or
  to aligned `/s/` and `/z/` phone intervals when phone alignment is
  available.
- **Off** — skip the detector entirely.

See [Sibilants](/docs/sibilants) for when "Off" is the better choice
(noisy recordings, music backgrounds, or lossy-compressed audio that
lacks the high-frequency content the detector needs).

## Speaker reference (optional)

Only appears when you have enrolled at least one reference via the
CLI. Selecting a reference turns on the speaker-similarity tile and
runs the embedding comparison against your chosen reference. See
[Speaker similarity](/docs/speaker-similarity).

## Adaptive pitch range

Checkbox, default **on**. When enabled, the analyzer computes a
speaker-specific F0 range from a first pass and uses that for the
second pass. Turn it off only if you are debugging the adaptive layer
— in normal use it is strictly better than fixed bounds.

## Optimize formant ceiling

Checkbox, default **on**. When enabled, the analyzer picks a formant
ceiling based on the estimated F0 range instead of using the fixed
default. Turn it off only if you want to pin the ceiling for a
specific analysis (for example, a reproducibility experiment).

## Whisper model

Drop-down listing the Whisper model sizes supported in this build.
Choices include `tiny`, `base`, `small`, `medium`, `large`.
Larger models are more accurate but slower, especially on CPU.

The default comes from the persisted CLI config (set via
`vocal-analyzer config set whisper_model …`). The web form override
only applies to the current analysis.

## Sample-rate guidance

The analyzer does not resample your input. To stay out of the
measurement-warning territory:

- **16 kHz or higher** — the hard floor for voice-quality / formant
  extraction. Below this, the whole voice-quality pipeline is
  skipped.
- **44.1 kHz or 48 kHz** — safe defaults for speech recording on
  consumer hardware.
- **Higher rates are fine.** The analyzer down-samples internally
  only when needed for specific sub-pipelines; your input is
  preserved for playback.

See [Recording tips](/docs/recording-tips) and
[Troubleshooting](/docs/troubleshooting).

## Transcription toggle

Transcription is enabled automatically when a Whisper model is
available. If the `transcribe` optional extra is not installed, the
dashboard surfaces an "unavailable" transcription status with an
install hint (`uv sync --extra transcribe`).

Turning transcription off silences timeline-word features and removes
the usual word-timestamp fallback for gated analysis, but leaves every
core acoustic metric intact.

## Goal profile

Selects which built-in profile the analyzer applies to the overlay
layer. See [Goal profiles](/docs/profiles) for the full list and the
effect on the dashboard.

## Errored-analysis retention

When an analysis fails it is kept as a failed row in the Studio
library (with its error message, plus Retry and Delete), so nothing
disappears silently. A background sweep then reclaims failed analyses —
and any audio they still hold — once they are older than
`errored_job_retention_days` (default **14**; set `0` to disable the
sweep and keep failures until you delete them by hand). The sweep only
ever touches failed analyses, never saved sessions, held takes, or
in-progress jobs.

This is a persisted CLI scalar, alongside `goal_profile` in
`config.toml`:

```
vocal-analyzer config set errored-job-retention-days 30
```
