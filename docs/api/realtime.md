# Realtime WebSocket API

The realtime API is a local, same-origin WebSocket used by the browser
microphone flow. It publishes transient preview packets while recording and
submits the final WAV through the normal durable job pipeline on stop.

WebSocket routes do not appear in `docs/api/openapi.json`; that artifact only
documents HTTP routes.

## Endpoint

`WS /api/v1/realtime/ws`

The server accepts one realtime session per WebSocket connection. A connection
must send a JSON `start` message before any binary audio frame.

## Authentication and resource limits

When `VOCAL_WEB_SECRET` is configured, offer the subprotocols
`vocal-realtime` and `vocal-auth.<token>`, where `token` is the key's UTF-8 bytes encoded with base64url
(`-` and `_`, without trailing `=` padding). The browser uses its Settings access
key. The server checks this credential before reading any message or allocating
recording buffers. It selects `vocal-realtime`, never the credential subprotocol. A
handshake with missing or invalid credentials is accepted and then closed with
policy code 1008, so browsers receive the code. Do not put the key in the URL.

Browser `Origin` must match the request `Host`. Reverse proxies must preserve
`Host`; `X-Forwarded-Host` is not trusted. Non-browser clients may omit `Origin`
but must supply the credential when configured. Without a configured secret,
no credential is needed and missing-Origin connections remain permitted.

`rolling_window_s` must be between 0.1 and 30 seconds; `packet_duration_s` must
be between 0.01 and 1 second and no greater than the rolling window. The browser
uses 2 seconds and 0.02 seconds respectively. Invalid values return the structured
`error` message with `validation_failed` before buffer allocation.

## Client Messages

### `start`

```json
{
  "type": "start",
  "config": {
    "schema_version": "realtime-config-v1",
    "sample_rate_hz": 16000,
    "channel_count": 1,
    "pitch_floor_hz": 75.0,
    "pitch_ceiling_hz": 600.0,
    "enabled_metrics": ["levels", "pitch", "rolling_pitch"],
    "rolling_window_s": 2.0,
    "packet_duration_s": 0.02,
    "profile": "feminine_reference"
  }
}
```

`schema_version` defaults to `realtime-config-v1` when omitted. `profile` and
`goal_profile` are accepted aliases for final batch analysis. `pitch_floor_hz`
and `pitch_ceiling_hz` also seed the final job's batch pitch bounds.

Supported `enabled_metrics` values are `levels`, `pitch`, `rolling_pitch`,
`sibilants`, `quality`, and `resonance`.

#### Held takes

A `start` message may carry an optional `finalize` block beside `config`:

```json
{
  "type": "start",
  "config": { "schema_version": "realtime-config-v1", "sample_rate_hz": 16000 },
  "finalize": { "mode": "hold", "label": "Pitch glide", "record_id": "3c9e6f0a-8d2b-4f71-9a35-5be0c2d4e817" }
}
```

With `mode: "hold"`, every way the session can end with analyzable audio (an
explicit `stop`, the idle cap and the duration cap) writes the WAV and creates a
job in the `held` status instead of queueing analysis. The `stopped` frame then
carries `"held": true`. `label` names the saved session; it is trimmed and cut to
120 characters, and an empty or non-string label is ignored. A missing block, or
any `mode` other than `"hold"`, keeps the default: analysis is queued on stop.

`record_id` names the practice take the audio belongs to and is stored as the
job's `input.record_id`. When present and not null it must be a lowercase UUID, which the
client takes from the id the take got at Start; a malformed id closes the session with
`validation_failed`, and `null` counts as omitted. The job id is derived from it, so
finalizing the same take again, for example after the client lost the first
`stopped` frame, returns the job already written instead of creating a second one.
Without `record_id`, every finalization creates a new job.

`POST /api/v1/jobs` accepts the same three fields as multipart form fields, for a
take whose recording the client kept and uploads later. `mode` is `analyze` (the
default) or `hold`, which creates a held job. `label` is trimmed and cut to 120
characters. `record_id` (a lowercase UUID; anything else answers 422) makes the
upload idempotent in the same way: uploading the same take again returns the existing job and does not queue a
second analysis while that job's audio is intact; when its audio is missing, the upload
restores it into the same job and may queue it again.

The client decides what happens to a held job. `POST /api/v1/jobs/{job_id}/analyze`
queues its analysis (Save); `DELETE /api/v1/sessions/{job_id}` deletes it and its
audio (Discard). Held jobs do not appear in the session list. A held job left
without a decision is deleted with its audio by the first watchdog sweep after 30
minutes. The sweep runs when the job list, a job's status, events or audio, a job's
analyze route or the session list is called, at most once every 30 seconds, so
without those requests the held WAV stays on disk until one of them runs a sweep. Every held job is deleted when the server restarts
([job lifecycle](../design/job-lifecycle.md)).

### Binary PCM

After `start`, send binary frames containing interleaved little-endian
`float32` PCM samples normalized to roughly `[-1.0, 1.0]`. For stereo input,
frames are interleaved by channel. The realtime analyzer downmixes to mono for
preview; the final WAV recorder preserves the configured channel count.

### `stop`

```json
{ "type": "stop" }
```

`stop` drains queued preview work, writes the recorded PCM to a WAV file, creates
a normal analysis job, and returns a `job_id`. Clients should then follow the
job status and SSE routes (`GET /api/v1/jobs/{job_id}` and
`GET /api/v1/jobs/{job_id}/events`) used by regular uploads.

### `discard`

```json
{ "type": "discard" }
```

`discard` closes the session and removes temporary audio without creating a job.

## Server Messages

### `started`

```json
{
  "type": "started",
  "config": {
    "schema_version": "realtime-config-v1",
    "sample_rate_hz": 16000,
    "channel_count": 1,
    "pitch_floor_hz": 75.0,
    "pitch_ceiling_hz": 600.0,
    "enabled_metrics": ["levels", "pitch", "rolling_pitch"],
    "rolling_window_s": 2.0,
    "packet_duration_s": 0.02
  }
}
```

### `packet_batch`

The server sends preview packets in `packet_batch` frames. It polls the session
about every 5 ms and sends every packet queued since the previous poll in one
frame, in order; most frames hold one packet, and bursts (startup, recovery from
backpressure, a slow reader) hold several. Clients handle the packets one at a
time in array order. The bundled client (`web/app/application/http.ts`) passes
each one to its packet callback.

Each element of `packets` uses `realtime-packet-v2`. The v2 envelope adds the
`pitch_ambiguous` reason code; nested exercise scores that carry that code use
`exercise-score-v3`. Consumers that only understand the earlier closed reason
sets should reject these explicit schema versions rather than interpreting
them as v1 payloads.

When a Pitch stair, Pitch glide or Intonation arc definition places its highest
and lowest targets so close that one constant pitch falls inside both tolerance
windows (the exercise library's `separation_policy` is `unscored-narrow-span`),
each voiced exercise score with a usable pitch carries the observed value with
`error: null`, `within_target: false` and `reason: "steps too close to score"`; an
ambiguous or missing pitch keeps its own reason. Phrase — read
a line (`separation_policy` `band-only`) sends that shape in place of every verdict
with `reason: "scored on the target band"`; its take is scored on the band from
the lowest target minus the tolerance to the highest target plus the tolerance.

```json
{
  "type": "packet_batch",
  "packets": [
    {
      "schema_version": "realtime-packet-v2",
      "packet_index": 0,
      "timestamp_s": 0.0,
      "input": {
        "sample_count": 320,
        "duration_s": 0.02,
        "rms": 0.12,
        "peak": 0.31,
        "clipping_fraction": 0.0,
        "is_silence": false
      },
      "frame": {
        "timestamp_s": 0.0,
        "duration_s": 0.02,
        "voiced": true,
        "confidence": "moderate",
        "reasons": ["live_preview", "pitch_ambiguous"],
        "f0_hz": 180.0,
        "rms_dbfs": -18.0,
        "peak_dbfs": -10.0,
        "clipping_fraction": 0.0
      },
      "rolling": null,
      "sibilants": null,
      "quality": null,
      "resonance": null,
      "status": {
        "analysis_latency_ms": 1.2,
        "queue_depth": 0,
        "dropped_packets": 0,
        "dropped_samples": 0,
        "reasons": []
      }
    }
  ]
}
```

`rolling`, `sibilants`, `quality`, and `resonance` are `null` when disabled. An
enabled one is always an object; while it has no estimate its confidence is
`unavailable` with a reason such as `warming_up` or `insufficient_signal`. Preview packets are transient and are not saved as analysis
history.

`frame.reasons` includes `pitch_ambiguous` while the F0 continuity prior and the
frame's strongest period disagree on a *voiced* frame (a silent frame is never
ambiguous; with pitch enabled it carries `live_preview` and `insufficient_signal`). The contextual period may hold the gauge for at most
100 ms; if lower spectral evidence persists after that, the free value is
displayed but remains ambiguous until the conflict clears — at the latest after
its 1 s budget, or immediately once the reading stops being octave-related to
the disputed candidate. An ambiguous frame may also arrive as `voiced: true`
with `f0_hz: null` when its uncorroborated value is withheld from display.
Clients must exclude every ambiguous pitch from dwell percentages, pitch
summaries, and exercise scores. Server-side, rolling pitch distributions and
the rolling-confidence denominator already exclude them, while the rolling
`% voiced` still counts ambiguous voiced frames as acoustically voiced.

`status.queue_depth`, `status.dropped_packets`, `status.dropped_samples`, and
`status.reasons` expose server-side backpressure. When stale audio is dropped,
packets include the `dropped_packets` reason; when queued work remains, packets
include `queue_backpressure`.

### `stopped`

```json
{
  "type": "stopped",
  "job_id": "3f2b8c1d9e4a4b6f8a7c5d2e1f0a9b8c"
}
```

The `job_id` belongs to the same durable job model returned by
`POST /api/v1/jobs`. A session started with `finalize: {"mode": "hold"}` adds
`"held": true` (see [Held takes](#held-takes)).

A `stopped` frame is also emitted automatically when an active session hits a
cap with analyzable audio (see [Session Limits](#session-limits)). In that case
it carries a `reason`:

```json
{
  "type": "stopped",
  "job_id": "3f2b8c1d9e4a4b6f8a7c5d2e1f0a9b8c",
  "reason": "duration_cap"
}
```

`reason` is `duration_cap` (absolute or stream-duration cap), `idle_timeout`
(client stopped sending audio) or `analysis_failed` (see [`interrupted`](#interrupted)).
An explicit `stop` has no `reason` field.

### `interrupted`

```json
{
  "type": "interrupted",
  "error": {
    "code": "realtime_audio_invalid",
    "message": "Live analysis stopped: analyzer exploded."
  }
}
```

When the live analyzer fails during a take, the server keeps the audio
recorded so far. With at least one second recorded it sends `interrupted`,
then finalizes the take and sends `stopped` with `"reason": "analysis_failed"`
(and `"held": true` for a held take). With less than one second it discards
the recording and sends one `error` with `realtime_audio_invalid` and the
message "Live analysis stopped. Less than one second was recorded, so nothing
was kept."

### `discarded`

```json
{ "type": "discarded" }
```

### `error`

```json
{
  "type": "error",
  "error": {
    "code": "validation_failed",
    "message": "sample_rate_hz must be between 8000 and 192000",
    "error": "sample_rate_hz must be between 8000 and 192000"
  }
}
```

Realtime errors reuse the HTTP structured error envelope inside the `error`
field. Current realtime-specific codes are:

- `realtime_protocol_error`: missing `start`, invalid JSON control message, or
  unsupported control message type.
- `realtime_audio_invalid`: malformed PCM, non-finite samples, empty recording,
  too-short recording on an explicit `stop`, or a live analysis failure before
  one second was recorded. (Reaching a cap with too-short
  audio is reported as `realtime_timeout` instead — see [Session Limits](#session-limits).)
- `realtime_session_limit`: the conservative active-session limit is already in
  use.
- `realtime_timeout`: the idle or absolute session cap was reached before there
  was enough audio to analyze, so the partial recording was discarded. When a
  cap is reached with analyzable audio the session is finalized instead and a
  `stopped` frame (with a `reason`) is sent — see [Session Limits](#session-limits).
- `audio_save_failed`: final WAV or durable job creation failed.
- `validation_failed`: the `start` config or final analysis settings are
  invalid.

## Session Limits

A realtime session is bounded so a forgotten or stalled tab cannot hold a slot
indefinitely:

- **Idle cap** (`idle_timeout`): the client stopped sending audio for longer
  than the idle window.
- **Absolute cap** (`duration_cap`): the session reached the maximum wall-clock
  duration, or the streamed audio reached the maximum recording length.

When a cap is reached the server finalizes the audio already captured exactly
like an explicit `stop` — it writes the WAV, submits the normal analysis job,
and sends a `stopped` frame carrying the matching `reason` — so the user still
gets a final report for what they recorded. If the captured audio is too short
to analyze, the recording is discarded and a `realtime_timeout` error is sent
instead.

## Final-Only Work

Transcription, alignment, speaker similarity, saved reports, history, and final
metric rendering remain final-only. They run after `stop` through the
job worker and can be observed through the same status/event flow as uploaded
audio.
