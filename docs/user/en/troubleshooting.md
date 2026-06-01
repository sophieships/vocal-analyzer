---
title: Troubleshooting
slug: troubleshooting
category: reference
---

# Troubleshooting

What to do when a recording produces surprising numbers, a stuck
analysis, or an unavailable tile.

## The pitch value looks extreme

- **Far too low** (below ~50 Hz): the pitch tracker is probably
  picking up creak or noise. Check the **pitch floor** setting — the
  default 75 Hz is usually fine; drop to 60 Hz if you know you have
  regular creak frames you want to keep, or raise it to 90 Hz to
  reject creak outright.
- **Far too high** (above ~600 Hz): likely an octave-jump error,
  where the tracker locks onto the first harmonic instead of the
  fundamental. Check whether the recording includes falsetto or very
  high-pitched content; if so, raise the pitch ceiling. If not,
  re-record — octave errors usually mean the signal has strong
  harmonic energy without a clear fundamental.

See [Pitch](/docs/pitch) for how the two-pass adaptive extraction
actually works.

## A tile says "unavailable"

The dashboard hides the value and shows a reason. Common causes:

- **`sample_rate_below_16khz`** — record at 16 kHz or higher. See
  [Recording tips](/docs/recording-tips).
- **`insufficient_usable_formants`** — the recording is too short or
  too unvoiced to aggregate stable formants. Record 3–30 seconds of
  connected speech.
- **`voice_quality_extraction_failed`** — an internal error in the
  voice-quality pipeline. Rare; see the job-status error text on the
  dashboard.
- **`sibilant_analysis_disabled`** — turned off in settings.
- **`onnxruntime_not_available`** — install the neural extra:
  `uv sync --extra neural`.
- **`model_not_downloaded`** — the WeSpeaker model file has not been
  fetched. See `docs/neural/wespeaker.md` in the repository.

The full reason-code enumeration lives in
[Methodology](/docs/methodology).

## A tile says "low confidence"

The value still renders, with a reason. Treat it as informational —
the metric is usable but less reliable than usual. Common reasons:

- **`high_f0_suppression`** — F0 above 175 Hz; voice-quality metrics
  fall back from the raw rung to the corrected rungs.
- **`low_snr`** — SNR below 30 dB; HNR and voice-quality metrics are
  the most affected. See the SNR warning tile for a full explanation.
- **`correction_failed`** — voice-quality correction could not
  complete; ladder fell back a rung.
- **`perturbation_unavailable`** — local jitter/shimmer could not be
  computed for this recording; other voice-quality fields may still
  render normally.

## The analysis is stuck

- **Status has not changed for a while.** The dashboard polls the
  backend every few seconds and shows the current stage. Whisper
  transcription is the slowest step on CPU — a multi-minute
  recording can take 5–10 minutes with the `medium` Whisper model.
- **Status is stuck for more than 30 minutes.** The backend watchdog
  flips stuck jobs to **error** at 30 minutes with a message
  suggesting a shorter recording or a smaller Whisper model. If you
  hit this, pick `tiny` or `base` and retry.
- **Status shows "error" immediately.** The recording failed to
  load. Most likely the file is corrupt, unsupported, or zero-length.

## Live microphone preview will not start

- **The browser asks for permission every time.** Allow microphone
  access for the exact origin you are using, such as
  `http://127.0.0.1:8642`. If you switch between `localhost` and
  `127.0.0.1`, the browser treats them as different sites.
- **Permission was denied.** Re-enable microphone access in browser
  site settings, then reload the dashboard and try **Live Mic** again.
- **No microphone was found.** Check the operating-system input device,
  then restart the browser if a newly attached USB interface does not
  appear.
- **AudioWorklet or WebSocket is unsupported.** Use a current desktop
  browser. Live preview depends on both APIs; upload mode still works
  without them.
- **The realtime connection closes during Stop.** The final job may
  still be running if it was already submitted. Check the dashboard
  history before recording the same take again.

See [Live microphone preview](/docs/realtime) for the full lifecycle,
storage, and live-vs-final explanation.

## Live preview feels delayed or drops packets

The app drops stale live packets rather than letting memory grow without
bound. If the Status tile reports dropped packets or the display lags:

- close other CPU-heavy apps;
- keep takes short while testing microphone placement;
- prefer running the browser and server on the same machine;
- use upload mode for canonical analysis when the live preview is under
  load.

Dropped live packets are a preview-quality warning. A stopped final
report is produced from the recorded WAV through the normal batch
pipeline.

## The numbers jump between takes

Most variability across short, back-to-back takes is real — voice is
variable. But systematic, large jumps usually point to one of:

- **Different recording conditions** — mic, distance, room, input
  gain. See [Recording tips](/docs/recording-tips).
- **Different formant mode** between sessions — whole vs per-vowel
  aggregation are not the same value. See
  [Methodology](/docs/methodology).
- **A warning fired on one session and not the other** — check the
  warning tile row.

## Nothing is rendering

- **Spectrum bars empty:** the analysis did not produce valid pitch
  or dispersion values. Check for "unavailable" confidence and the
  reason codes listed above.
- **Vowel space / per-vowel cards hidden:** vowel timing did not find
  enough distinct classes, or the transcript/alignment layer needed for
  timing was unavailable. These cards hide silently when empty rather
  than showing a placeholder.
- **History sidebar empty:** the local storage layer may not be
  writable. Check disk permissions on the platform-data directory.

## How to file a useful report

When something looks wrong and you want to report it:

- Note the **recording conditions** (mic, sample rate, duration).
- Screenshot the dashboard including the warning row and confidence
  badges.
- Copy the **reason codes** that appear on unavailable / low-
  confidence tiles.
- Mention which **formant mode** and **goal profile** were active.

That set of information is usually enough to reproduce or
disambiguate a dashboard surprise.
