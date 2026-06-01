# Realtime Feedback Contract

## Summary

The realtime vocal analyzer is a local live-preview subsystem layered beside
the existing batch analyzer. It is designed to help a speaker see microphone
input, voicing, preview F0, and rolling acoustic cues while recording. It does
not replace the saved analysis pipeline, and it does not make clinical,
perceptual, or gender-classification claims about live values.

When a realtime session stops, the app writes the captured audio as a WAV file
and submits it through the normal job pipeline. The resulting `AnalysisResult`
is the canonical saved report. Live packets are transient preview data with
their own schema and are not persisted as `AnalysisResult` payloads.

## Metric Tiers

| Tier | Cadence | Examples | Contract |
|------|---------|----------|----------|
| Live frame | 20 ms audio hop; UI may render at 20-50 Hz | RMS level, peak, clipping, silence, voicing, preview F0 | Direct feedback from the recent input frame or a short analysis window. F0 is a preview estimate and may lag by the estimator window. |
| Rolling | 100-500 ms publication over a trailing window | F0 percentiles, IQR, semitone SD, percentage voiced, sibilant candidates, proxy quality and resonance cues | Trailing-window estimates with confidence labels and reason codes. They can be unavailable while warming up or when the signal is unsuitable. |
| Final | After stop, through the existing batch job | Current pitch, formants, resonance proxy, voice quality, HNR, sibilants, transcription/alignment, speaker similarity, summaries, history | Canonical saved report produced by the batch analyzer and stored in normal history. |

The 20 ms target is the microphone packet and display cadence. It is not a
promise that every acoustic metric is meaningful at 20 ms. Level and clipping
can update immediately. F0 needs a longer window. Rolling statistics,
sibilants, resonance, and quality proxies need trailing context. Transcription,
speaker similarity, corrected H1*, H1*-A3*, CPPS, jitter, shimmer, and LTAS
remain final-only unless a later design record explicitly adds realtime
variants.

## Data Boundary

Realtime payloads use schemas whose names start with `realtime-`, such as
`realtime-config-v1`, `realtime-packet-v1`, and `realtime-summary-v1`. They are
separate from the durable `AnalysisResult` schema. The Python DTOs are frozen
dataclasses with explicit `to_dict()` and `from_dict()` methods, not Pydantic
models.

Realtime packets carry machine-readable confidence and reason codes. Reason
codes are analyzer data, not UI prose. Clients may translate them into copy,
but stored packets and tests should use the stable codes.

The initial reason-code set is:

- `live_preview`
- `trailing_window`
- `warming_up`
- `insufficient_signal`
- `insufficient_voiced_frames`
- `clipping_detected`
- `low_snr`
- `queue_backpressure`
- `dropped_packets`
- `final_only`
- `experimental`

## Transport And Runtime Boundaries

The transport is same-origin browser-to-local-FastAPI WebSocket. There is no
cloud service, hosted multi-user state, account layer, or cross-device sync in
the realtime contract.

The browser audio thread only captures, mixes down, packetizes, and performs
minimal input preview work. Heavier analysis runs in the Python realtime
package and in server-side worker tasks outside the WebSocket receive loop.
Backpressure is explicit: bounded queues may drop stale packets, and packets
surface queue depth and drop counts so clients can show degraded realtime
status without pretending that no data was lost.

## Evidence Boundary

Live values are descriptive feedback for practice and monitoring. They are not
durable metrics, clinical measurements, speaker-identity decisions, or
validated perceptual classifications. The final batch analyzer keeps the
project's existing evidence vocabulary and validation boundaries.

Experimental live resonance is hidden by default and confidence-gated. It may
help with qualitative practice during a session, but whole-recording formant
dispersion remains the continuity baseline for history, benchmark comparisons,
and saved reports.
