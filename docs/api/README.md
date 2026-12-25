# API v1

The HTTP API is mounted under `/api/v1`; legacy `/api/*` paths are not mounted. The bundled
dashboard builds every API URL in `web/app/application/http.ts`.

The committed route contract is `docs/api/openapi.json`. Regenerate it with `make openapi`; CI
fails if it drifts from the application. Its operations declare their observed response statuses,
write access-key and origin errors, audio media types and event streams. Errors use the shared
`ApiErrorEnvelope` schema. WebSocket routes have a separate contract.

## Errors

Every error uses the envelope from `vocal_analyzer.web.errors.ApiError`:

```json
{"code": "validation_failed", "message": "Human-readable text", "error": "Human-readable text", "details": {}}
```

`code` is a stable machine-readable slug; `details` may be absent.

## Access key

A `POST`, `PUT`, `PATCH` or `DELETE` request under `/api/` whose `Origin` header names another
origin than its `Host` returns `403 cross_site_request`, whether or not an access key is set. A
page on another site therefore cannot write to the local server; clients that send no `Origin`
(the CLI, `curl`, scripts) are not affected. The realtime WebSocket likewise closes with code 1008
when its handshake carries an `Origin` other than the server's own.

With `VOCAL_WEB_SECRET` unset (the default), the API has no authentication. With it set:

- `POST`, `PUT`, `PATCH` and `DELETE` requests under `/api/` need the key in the `X-Vocal-Auth`
  header: a missing header returns `401 auth_required`, a wrong key `403 auth_invalid`. Read-only
  routes stay open.
- The realtime WebSocket needs the key as a `vocal-auth.<base64url key>` subprotocol; otherwise
  it closes with code 1008.

`GET /api/v1/auth` returns `{"required": true|false}`. `POST /api/v1/auth/check` is a no-op write
that returns 200 when the key is accepted. There are no accounts, TLS or encryption at rest. `serve`
binds to `127.0.0.1` by default; if you expose it, set the key and treat recordings, transcripts,
results and speaker enrollments as sensitive.

## Recordings and sessions

- `POST /api/v1/jobs` stores the upload as a per-job artifact and, after analysis, the result JSON.
  `POST /api/v1/sessions/{session_id}/jobs` reruns a saved session; the rerun job's `input` carries
  `rerun_of` (the saved session's id) and `input_sha256` (that session's input hash, null for a
  session saved without one) beside its settings, so a retry through
  `POST /api/v1/jobs/{job_id}/analyze` stamps the same provenance. Uploads accept `.wav`, `.mp3`,
  `.aif`, `.aiff`, `.flac` and `.m4a` (any case); `.m4a` needs ffmpeg. Other suffixes return
  `422 validation_failed`. Uploads, including
  speaker references, are capped at 500 MiB (524,288,000 bytes) and return `413 upload_too_large`
  above that.
- `GET /api/v1/sessions` and `GET /api/v1/sessions/{session_id}` list and read completed sessions;
  `DELETE /api/v1/sessions/{session_id}` removes the job record and its artifacts.
- `GET /api/v1/jobs/{job_id}/audio` and `GET /api/v1/sessions/{session_id}/audio` take their content
  type from the suffix allowlist. Completed analyses (`done`) and held live takes play inline; jobs
  in any other status and other suffixes are served as `application/octet-stream` attachments. Both
  send `Content-Security-Policy: sandbox` and `X-Content-Type-Options: nosniff` and support byte
  ranges.
- `POST /api/v1/references` enrolls a speaker reference and stores its embedding and provenance,
  not the audio; `DELETE /api/v1/references/{name}` removes it. A reference upload with an
  unsupported suffix, or audio that cannot be decoded or is too short, returns
  `422 validation_failed`; a failed model run returns `503 neural_unavailable`. When the WeSpeaker
  model is available, completed sessions also store a private embedding sidecar.
  `GET /api/v1/sessions/similarity-trajectory?reference=earliest` (or an enrolled name) returns
  cosine scores against that reference among sessions embedded by the current speaker model; a
  reference enrolled with another model returns `409 embedding_model_mismatch`. A missing sidecar
  is recomputed first, and sessions whose sidecars are still absent, or are malformed or from
  another model, are skipped and counted. Raw embeddings are never returned.
- Completed sessions are never deleted by the retention or watchdog sweeps; a completed rerun
  replaces the session it re-analyzed. Errored analyses are deleted with their audio
  once they have been errored for `errored_job_retention_days` (default 14; `0` disables it); the
  server checks at startup and every 24 hours. An analysis with no progress for 30 minutes, or one
  still running when the server restarts, becomes errored. An unsaved held Practice take is deleted
  after 30 minutes without a save or discard, and at restart.

## Evidence status and settings

Completed analyses carry an `evidence_status` object, and each metric carries
`extras.evidence_status` when it maps to a tier. `GET /api/v1/evidence-status` returns the tier
catalog and boundary text before any analysis exists. What each tier claims is in
[`docs/validation.md`](../validation.md).

`GET /api/v1/config` includes `analysis_settings`, the resolved submission fields (engine defaults
plus saved profile, `pitch_floor`, `pitch_ceiling`, `formant_mode`, `sibilant_method` and the Whisper
model/backend). `PUT /api/v1/config` accepts those four analysis defaults; a pitch value outside the
engine bounds returns `422 validation_failed`, a ceiling not above the floor returns
`422 config_validation`, and
`formant_mode` is `whole` or `both`, never `per_vowel` alone. A jobs request that omits a pitch bound, the
formant mode or the sibilant method uses the engine default, not the saved one; an omitted goal
profile, Whisper model or backend uses the saved one. Results record the `analysis_settings` they ran with; older
results may lack them.

## Practice records

- `POST /api/v1/practice-records` creates a record. Its `record_id` is required and must be a
  lowercase UUID, which clients take from the id the take got at Start; a missing or malformed
  id answers 422 (the server does not check it against Start). Records the
  installed app stored earlier under 12 hex characters still list and delete. A `record_id`
  already stored returns 200 with
  the stored row when the body carries the same take and `409 practice_record_conflict` when it
  does not. `self_rating` is not part of that comparison: a different rating replaces the stored
  one. A `record_id` whose record was deleted returns `409 practice_record_deleted` and writes
  nothing, after a server restart as well.
- `GET /api/v1/practice-records` returns the records in `items` and the ids of deleted records in
  `deleted_ids`, so take recovery offers no take whose record was deleted.
- A record stores no analysis id. Its `session_id` in both responses is the newest analysis whose
  job `input.record_id` is the record's id, or null when none exists. The create body has no
  `session_id`; a body that sends one answers 422. `jobs.db` indexes `input.record_id`, and
  `migrate --rebuild-index` keeps it. A record copied from `practice_records.json` with a
  `session_id` gives that analysis the record's id when the analysis has none.
- Practice records and the ids of deleted records live in `practice.db` in the data directory. The
  first time a server process opens it, at startup, it copies the records and deleted ids from the
  files older versions wrote, `practice_records.json` and `practice_deleted_ids.json`, and never
  writes those files. While either file cannot be read, the server does not start and logs the
  file name; a file that becomes unreadable after startup makes `GET`,
  `POST /api/v1/practice-records` and `DELETE /api/v1/practice-records/{record_id}` return
  `503 practice_history_unreadable` with the file name and copy nothing until it is restored.

## Preferences

`GET /api/v1/preferences` returns the structured web preferences from `preferences.json`
(`schema_version` 2: `target_overrides`, `layout`, `display`, `surface_display`) and an `ETag`
header, a quoted SHA-256 of the document's canonical JSON. The file has no revision field, so files
written by older builds or edited by hand get a tag too.

`PATCH /api/v1/preferences` merges a partial update: `display` and each `surface_display` surface
merge per field, `target_overrides` per metric (`null` clears one), and a `layout` surface replaces
that surface's blocks. The response carries the new `ETag`. With an `If-Match` header the update
applies only when the stored preferences still have that exact tag; otherwise it returns
`409 preferences_conflict` and writes nothing. Without `If-Match` the update merges unconditionally,
which keeps older clients and scripts working.

The bundled dashboard sends the `ETag` of the last preferences it read or wrote as `If-Match`. On a
conflict it reads the preferences again; Settings keeps the user's unsaved edits, takes the newer
saved values for everything else, and saves only the fields the user changed.

## Realtime

Live preview is a separate protocol: `realtime-*` preview packets are neither `AnalysisResult`
payloads nor history records. Stopping a live session submits the captured audio as a normal job,
whose `job_id` is followed through `GET /api/v1/jobs/{job_id}/events`. The wire format is in
[`realtime.md`](realtime.md); the design and metric tiers are in
[`docs/design/realtime-feedback.md`](../design/realtime-feedback.md).
