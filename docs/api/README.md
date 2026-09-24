# API v1

The HTTP API is mounted under `/api/v1`. Legacy `/api/*` paths are not
mounted; the dashboard ships with the server and uses
`web/app/application/http.ts` as the single URL-construction point for API
calls.

Errors use the structured envelope from `vocal_analyzer.web.errors.ApiError`:

```json
{
  "code": "validation_failed",
  "message": "Human-readable text",
  "error": "Human-readable text",
  "details": {}
}
```

The committed OpenAPI contract lives at `docs/api/openapi.json`. Regenerate it
with `make openapi`; CI fails if the artifact drifts from the application.

## Realtime live-preview contract

Realtime microphone feedback is a separate transient protocol from saved
analysis results. The live WebSocket contract uses `realtime-*` schemas and
publishes preview packets for UI feedback. Those packets are not
`AnalysisResult` payloads and are not durable history records.

The target microphone hop is 20 ms, but that is an input and display cadence,
not a guarantee that every metric is meaningful at 20 ms. Level, peak, clipping,
and silence can update immediately. Preview F0 uses a longer backend analysis
window. Rolling pitch, sibilant, quality, and experimental resonance estimates
publish over trailing windows with confidence labels and reason codes.

Stopping a realtime session finalizes captured PCM as a WAV file and submits a
normal analysis job. The returned `job_id` is followed through the existing job
event stream, and the completed batch `AnalysisResult` remains the canonical
saved report.

The full design boundary, metric tiers, and initial reason-code vocabulary are
documented in [`docs/design/realtime-feedback.md`](../design/realtime-feedback.md).
The concrete WebSocket wire format is documented in
[`docs/api/realtime.md`](realtime.md). WebSocket routes are not represented in
OpenAPI, so `docs/api/openapi.json` remains the HTTP route contract only.

## Local storage and privacy boundary

The API is local-first. It does not implement accounts, authentication,
authorization, TLS, or encryption-at-rest. If you bind the service to a
network interface, put it behind your own access controls and treat
recordings, transcripts, result JSON, and speaker enrollments as
sensitive data.

`POST /api/v1/jobs` stores the uploaded audio as a per-job artifact and,
after analysis, persists result JSON for history, rerun, and comparison
views. Completed sessions are visible through `GET /api/v1/sessions`
and `GET /api/v1/sessions/{session_id}`. The original audio for a saved
session is available through `GET /api/v1/sessions/{session_id}/audio`.
`DELETE /api/v1/sessions/{session_id}` removes the job record and its
per-job artifacts.

Audio uploads and reruns accept `.wav`, `.mp3`, `.aif`, and `.aiff` suffixes
(case-insensitive); other suffixes return `422 validation_failed`. Both audio
routes derive their content type from this fixed allowlist using the stored
artifact suffix. Completed analyses and finalized held PCM takes play inline;
pending or errored jobs, and legacy artifacts with other suffixes, are served
as `application/octet-stream` attachments. The audio responses include
`Content-Security-Policy: sandbox` and `X-Content-Type-Options: nosniff` and
preserve HTTP byte-range playback.

When the optional WeSpeaker model is available, completed web sessions also
store a private embedding sidecar. `GET
/api/v1/sessions/similarity-trajectory?reference=earliest` returns derived
cosine scores against the earliest session in the newest usable model cohort;
an enrolled reference name may replace `earliest`. The typed response skips sessions whose
sidecars are absent, malformed, or model-incompatible and reports their count.
Raw embeddings are never part of this response or the normal job/session JSON.

`POST /api/v1/references` creates a local speaker enrollment. The
reference upload is capped by the same 500 MB upload limit as job
uploads and returns the same structured `upload_too_large` 413 error.
The resulting enrollment stores the embedding and provenance metadata,
not the source reference audio. `DELETE /api/v1/references/{name}`
removes the enrollment JSON.

There is no automatic age-based retention window today. Data remains in
the platform data directory or Docker volume until deleted through the
API/UI or removed manually.

The OpenAPI schema is regenerated from the application and is the
committed route contract. Today it does not enumerate every structured
non-2xx envelope, such as upload 413s, missing-session 404s, duplicate
reference 409s, or neural-unavailable 503s. Treat this README's error
section as the canonical error-envelope documentation until those
responses are added to the route annotations.

## Evidence Status

Completed analysis payloads include an `evidence_status` object alongside the
`metrics` array. Each metric dictionary also carries
`extras.evidence_status` when the metric maps to a documented evidence tier.
The tiers are acoustic evidence labels plus one explicit PVQD voice-quality
perception tier: `externally anchored`, `externally validated perception`,
`continuity-tested`, `descriptive only`, and `experimental`.
For v0.1, `externally anchored` is intentionally narrow: selected acoustic
pitch checks against PTDB-TUG REF F0 tracks, selected formant reproducibility
checks on licensed SpAA-LAB sustained vowels, and project-generated synthetic
acoustic formant checks. Project-generated seeded-noise voice-quality rows are
continuity-tested acoustic smoke checks, not external anchors; their optional
offline comparator CSV is a parser/mapping fixture until a real external-tool
export is added, not a runtime VoiceSauce/openSMILE dependency. The PVQD tier is
limited to CAPE-V voice-quality ratings; it is not a perceived-gender,
clinical, speaker-identity, or outcome-validation claim.

Benchmark validation reports may include synthetic recording-stressor
aggregates for warning behavior, missing rates, confidence downgrades, and
control-minus-clean drift. Those fields describe constructed benchmark
transforms only; clients should not present them as universal device,
microphone, room, codec, accent, or population robustness.

`GET /api/v1/evidence-status` returns the static tier catalog and the shared
validation-boundary text for API clients that want to render the labels before
an analysis has completed.

### Analysis settings provenance

`GET /api/v1/config` includes `analysis_settings`: the fully resolved submission
fields, combining engine defaults with the saved profile, analysis defaults
(`pitch_floor`, `pitch_ceiling`, `formant_mode`, `sibilant_method`) and Whisper
model/backend. `PUT /api/v1/config` accepts those four analysis defaults; a pitch
range outside the engine bounds or with the ceiling not above the floor returns 422
`config_validation`, and `formant_mode` is `whole` or `both`, never `per_vowel`
alone. The web client reads this object afresh for uploads, reruns,
and live starts; unsaved Settings edits do not change a submission. A jobs request
that omits a field uses the engine default, not the saved one.
Live starts include these fields alongside the streaming configuration. Final
job/session results include `analysis_settings` with the resolved inputs passed to
the worker. Transcription and alignment status continue to report runtime
availability and resolved backends. Older results may lack provenance.
