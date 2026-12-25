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
| Live frame | 20 ms audio hop; UI may render at 20-50 Hz | RMS level, peak, clipping, silence, voicing, preview F0 | Direct feedback from the recent input frame or a short analysis window. The displayed F0 describes audio centered 125 ms before a full packet arrives at the default settings. |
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

## Live and saved pitch

Both paths use the same causal 55 Hz high-pass, selective 2.5 kHz low-pass
for [noisy autocorrelation](../../benchmarks/validation/PROB_PITCH.md#noise-and-frication)
and Viterbi transition costs in vocal-core. The default window is 50 ms with a
10 ms hop. Live analysis uses fixed bounds (75–600 Hz by default) and commits
each estimate after ten future hops. Saved analysis follows the full recording
and normally refines a 60–700 Hz first pass with adaptive bounds. With identical
samples and settings the standalone decoders have identical frame centers and
counts after streaming flush. Later context can change the saved path. Native
and WASM outputs for each decoder must match bit for bit.

For complete 20 ms packets, the first seven report `warming_up` without adding
pitch samples. At 160 ms the smoother releases centers at 25 and 35 ms, delayed
by 135 and 125 ms before computation. Each subsequent packet also delivers two
frames to rolling pitch and to the resonance scale's time-aligned harmonic
windows. Only the newer frame appears in the packet. Stopping sends no extra
preview packets. The saved decoder processes the whole take, including the tail.
See [measured latency and agreement](../../benchmarks/validation/PROB_PITCH.md).

`timestamp_s` marks the start of the capture hop. Levels, quality and LPC
resonance follow capture. `frame.timestamp_s` marks the pitch center on the
source clock, held at the initial timestamp during warmup. Pitch exercises
use that center, resonance exercises use capture time. Sibilant periodicity
uses the corresponding delayed audio when preview pitch is enabled.
Practice gates the trailing 300 ms LPC median with the displayed pitch frame.
Its center falls inside that window. At onset the display waits for two voiced
packets. At offset the median can remain visible until delayed voicing stops.

Live voicing requires both a voiced path and a matching window above the room
level gate. Confidence uses the selected candidate's periodicity (high from
0.70, moderate from 0.40, otherwise low). Unvoiced frames have unavailable
confidence. If the octave above is in range and half-period correlation is
at least 0.95, the gauge can show the estimate with `pitch_ambiguous`.
These frames count toward percent voiced. Rolling F0 and its confidence,
resonance scale harmonics, exercise scores, Practice dwell, trace points
and recap samples exclude them. The Practice trace draws a labeled gap.

## Transport And Runtime Boundaries

Neither build has a cloud service, accounts or cross-device sync in the realtime path.

- **Installed:** the browser streams PCM packets over a same-origin WebSocket
  (`/api/v1/realtime/ws`) to the local FastAPI server. Analysis runs in the Rust core through its
  binding (`vocal_analyzer.realtime.core_analyzer`), off the receive loop, behind a bounded input
  queue (`web/realtime_sessions.py`).
- **Browser:** live audio goes to the live worker (`web/app/worker/live-capture.ts`), which runs
  the Rust core compiled to WebAssembly (`web/app/worker/live-core.ts`). Worker ownership and the
  live lease are described in `web/app/worker/README.md`.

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

Practice can mark one resonance value from a live snapshot or a saved take on the gauge. A gray
line marks the value. A gray strip shows how much a live reading varied in its 3-second window.
The mark has no in-band color, goal band or score. It lasts until the page reloads.

The gauge label gives the value, source and task. Outside a chain it says “outside a vowel chain”.
Place the gauge caption to the left of the live marker, on the side of the line with more room.
Both the gauge and **Your mark** in Take settings say “without audio” when a saved take has no
recording. A matching saved take with audio looks like this on the gauge.

> 1100 Hz from a saved take on “ee” step 1.

**Your mark** adds the live pitch or saved recording date when available, then names the
measurement method. A locked vowel baseline appears after the mark. A live snapshot might read
as follows.

> Your mark is 1180 Hz from a live snapshot on “ee” step 1, pitch near 180 Hz. Measured with live_lpc_f1_f3_v1.

The screen reader announcement uses the first sentence. If a live range is available it adds
“The reading varied over 1120–1240 Hz.” Clear announces “Your mark was cleared.”
Screen readers cannot reach the gauge label, so the page also has its microphone note as a sentence,
“Your mark was made with a different microphone, browser or site data.” or “The app can't confirm that
your mark was made with this microphone.” It is announced when it appears or changes; while a
sheet is open, that waits until the sheet closes. A mark set in Take settings is announced there and
not again when the sheet closes. Like **Your mark** in Take settings, the sentence is absent in the
contrast exercise and without the resonance gauge.

Two readings from the same live estimator do not share one bias. The live estimate is
(F3 - F1) / 2 from a short LPC window, and its error depends on pitch. With the formants held fixed, the reading falls from about
964 Hz at 110 Hz to about 671 Hz at 180 Hz (`test_live_dispersion_moves_with_pitch_when_formants_are_fixed`
in `tests/test_realtime/test_resonance.py`): the shipped peak filter's 80 Hz bandwidth floor drops
the fitted F3 pole at the higher pitch and a broader pole takes its slot
([resonance-estimators.md](../science/resonance-estimators.md), Live peak filter). The vowel and the
sounds around it move the reading too, and so can another microphone. So the panel asks for the same vowel at a similar pitch, and Pin
picks a saved take only when it matches the current task and has the setup tag of the current microphone:

- Eligible takes have a finite `median_dispersion_hz` from the current live estimator
  (`dispersion_estimator` equal to the catalog's `live_resonance_estimator`). The check reads
  canonical Hz; the display unit (Hz or cm) does not change it.
- **Pin matching take** uses the newest eligible take whose `chain_vowel` and `chain_step` equal the
  current ones (both null outside a chain) and whose saved analysis has the setup tag of the
  microphone Practice listens to between takes. Without one, Pin is disabled and says what it needs.
  A take without a saved analysis or tag is unknown, and so is a microphone that is still opening or
  that the browser does not name. From the end of a take until Save or Discard no microphone is open, so
  Pin waits. Firefox and Safari name none until the page has opened one, so there
  Pin waits for the first Start after each page load. By Chromium's source, Chrome on Android does not say which
  input its default is, so a take from the default input has no tag there.
- On Windows, the inputs of one sound chip can share a group. A take saved from the default input by
  v0.4.0 or earlier then has the tag of the first input of that group, so Pin can match it with the wrong
  microphone. A new take has the tag of its own microphone, or none if another one of the group shares
  its name.
- **Pin another take (exploration)** uses the newest eligible take of another task. Without a match it
  uses the newest take of the current task, whose microphone differs or is unknown, if there is one.
- After the task and any recording date, the panel appends “, not your current task” and
  “, with a different microphone, browser or site data” or “, microphone not known” where they apply.
  The gauge label has room for one note on a phone: “, not your current task”, else “, different setup” or
  “, setup not known”.
  The tag also depends on the browser, its site data and the app's address, so a different tag does not
  name the microphone alone. The task is compared once, when the take is pinned; the tag is compared
  again when the input changes, the take's analysis finishes or the saved takes load again. While no
  input is open, as at each Start, the mark keeps its last note.
  A take can still be in analysis then, as after a save here, from the recovery notice, in another tab
  or on another device. While Practice shows the resonance gauge, it asks every 3 seconds whether that
  has ended.
- The take context gets the **Pin matching take** pin as `snapshot_source_record_id`, if it is of the task
  the take starts on. After Start, Practice first checks whether it may use the microphone, and asks for
  it if it has to. The pin that is set when that check ends is the take's; a change after that, also
  while the take's own input is still opening, does not count. The browser can open another input for the
  take than the one Practice listened to. So before anything is recorded, the pin is compared with the
  tag of the input that opened, and the take context and its take log drop it unless the two match. Pin
  is disabled until that tag is known.

Studio, history and assessment keep whole-recording formant dispersion; the snapshot never feeds
them, the recap's progress figures or the session plan.
