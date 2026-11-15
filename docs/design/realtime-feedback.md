# Realtime Feedback Contract

## Summary

Realtime feedback is a live-preview subsystem beside the batch analyzer. It shows microphone input,
voicing, preview F0 and rolling acoustic cues while recording. It does not replace the saved
analysis and makes no clinical, perceptual or gender-classification claim about live values.

When a live session stops, the captured audio is written as a WAV file and submitted as a normal
job. The resulting `AnalysisResult` is the saved report; live packets are transient preview data
with their own schema and are never stored as `AnalysisResult` payloads.

## Metric Tiers

| Tier | Cadence | Examples | Contract |
|------|---------|----------|----------|
| Live frame | 20 ms audio hop; UI may render at 20-50 Hz | RMS level, peak, clipping, silence, voicing, preview F0 | Direct feedback from the recent input frame or a short analysis window. F0 is a preview estimate and may lag by the estimator window. |
| Rolling | 100-500 ms publication over a trailing window | F0 percentiles, IQR, semitone SD, percentage voiced, sibilant candidates, proxy quality and resonance cues | Trailing-window estimates with confidence labels and reason codes. They can be unavailable while warming up or when the signal is unsuitable. |
| Final | After stop, through the batch job | Pitch, formants, resonance proxy, voice quality, HNR, sibilants, transcription/alignment, speaker similarity, summaries, history | Canonical saved report produced by the batch analyzer and stored in normal history. |

The 20 ms target is the packet and display cadence, not a promise that every metric is meaningful
at 20 ms. Level and clipping update immediately; F0 needs a longer window; rolling statistics,
sibilants, resonance and quality proxies need trailing context. Transcription, speaker similarity,
corrected H1*, H1*-A3*, CPPS, jitter, shimmer and LTAS are final-only.

## Data Boundary

Realtime payloads use schemas whose names start with `realtime-` (`realtime-config-v1`,
`realtime-packet-v2`), separate from the durable `AnalysisResult` schema. The Python DTOs in
`vocal_analyzer.realtime.models` are frozen dataclasses with explicit `to_dict()` and `from_dict()`,
not Pydantic models.

Packets carry machine-readable confidence and reason codes. Reason codes are analyzer data, not UI
prose: clients translate them into copy, and stored packets and tests use the codes. The set is
`REALTIME_REASON_CODES` in `realtime/models.py`: `live_preview`, `pitch_ambiguous`,
`trailing_window`, `warming_up`, `insufficient_signal`, `insufficient_voiced_frames`,
`clipping_detected`, `low_snr`, `queue_backpressure`, `dropped_packets`, `final_only`,
`experimental`.

## Pitch ambiguity contract

Realtime F0 uses a continuity prior to suppress brief octave flips when a higher harmonic
momentarily dominates. On one frame, autocorrelation cannot tell that transient from a genuine
octave-up jump, so when the prior displaces the frame's strongest period the packet carries
`pitch_ambiguous`.

The contextual `f0_hz` may hold the live gauge steady for at most 100 ms. It is not treated as
measured pitch: rolling distributions, exercise scores, Practice dwell percentages, trace points
and recap samples exclude the frame, and the Practice trace draws a labelled gap. At the hold
limit, a bounded odd-harmonic FFT (under 5 ms at the 80 ms window, run only on release or conflict
frames) checks whether a dominant H2 still supports the lower candidate. If it does, the free
estimate is shown but stays `pitch_ambiguous` until the conflict clears; the old octave is never
held past the time budget. This is conflict detection, not a lower-octave preference: genuine
high-pitch stretches release to their free reading, and smooth glides follow the continuity rules.
The tuning evidence (#460) is a private replay corpus labelled by wide fixed-range Praat AC∩CC
agreement; it is diagnostic, not a public benchmark or a general accuracy claim.

## Transport And Runtime Boundaries

Neither build has a cloud service, accounts or cross-device sync in the realtime path.

- **Installed:** the browser streams PCM packets over a same-origin WebSocket
  (`/api/v1/realtime/ws`) to the local FastAPI server. Analysis runs in the Rust core through its
  binding (`vocal_analyzer.realtime.core_analyzer`), off the receive loop, behind a bounded input
  queue (`web/realtime_sessions.py`).
- **Browser:** live audio goes to the Pyodide acoustic worker (`web/app/worker/live-capture.ts`),
  which runs the same analyzer through `vocal_analyzer.realtime.browser.BrowserRealtimeSession`
  (`web/app/worker/live-worker.ts`). Worker ownership and the live lease are described in
  `web/app/worker/README.md`.

In both, the audio thread only captures, mixes down and packetizes. Backpressure is explicit:
packets report queue depth and dropped-packet counts (`queue_backpressure`, `dropped_packets`) so
clients can show when audio was dropped.

## Evidence Boundary

Live values are descriptive feedback for practice and monitoring. They are not durable metrics,
clinical measurements, speaker-identity decisions or validated perceptual classifications.
Evidence tiers and validation limits (`docs/validation.md`) apply only to the saved batch
report.

Live resonance is experimental and confidence-gated. It is not in the protocol's default metric
set, but Practice requests it and shows it as a gauge (formant dispersion in Hz by default).
Whole-recording formant dispersion remains the continuity baseline for history, benchmark
comparisons and saved reports.

### Live snapshot reference

Practice can freeze one live resonance value as a reference on the resonance gauge: a grey tick at
the value and, for a value taken from the gauge, a grey arc over how much the reading varied in its
3-second window. It is neutral: no in-band colour, no goal band, no score. The reference holds for
the page load and is never stored. Its caption starts "Live snapshot reference" and names the vowel
chain step and, for a value taken from the gauge, the pitch it was read at.

Two readings from the same live estimator do not share one bias. The live estimate is
(F3 - F1) / 2 from a short LPC window, and its error depends on pitch. With the formants held fixed, the reading falls from about
964 Hz at 110 Hz to about 671 Hz at 180 Hz (`test_live_dispersion_moves_with_pitch_when_formants_are_fixed`
in `tests/test_realtime/test_resonance.py`): the shipped peak filter's 80 Hz bandwidth floor drops
the fitted F3 pole at the higher pitch and a broader pole takes its slot
([resonance-estimators.md](../science/resonance-estimators.md), Live peak filter). The vowel and the
sounds around it move the reading too. So the panel asks for the same vowel at a similar pitch, and Pin picks a saved take only when
it matches the current task:

- Eligible takes have a finite `median_dispersion_hz` from the current live estimator
  (`dispersion_estimator` equal to the catalog's `live_resonance_estimator`). The check reads
  canonical Hz; the display unit (Hz or cm) does not change it.
- **Pin matching take** uses the newest eligible take whose `chain_vowel` and `chain_step` equal the
  current ones (both null outside a chain). Without one, Pin is disabled and says what it needs.
- **Pin another take (exploration)** uses the newest eligible take of another task and labels it
  "Exploration, not your current task". Only a matching pin is written to the take context as
  `snapshot_source_record_id`.

Studio, history and assessment keep whole-recording formant dispersion; the snapshot never feeds
them, the recap's progress figures or the session plan.
