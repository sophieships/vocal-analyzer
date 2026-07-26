---
title: Storage and privacy
slug: storage-privacy
category: how-to
---

# Storage and privacy

Vocal Analyzer is local-first. The web app and CLI store recordings,
analysis results, settings, and speaker references on the machine where
you run them. There is no account system, no built-in authentication,
and no encryption-at-rest layer in the application.

## What is stored

Completed analyses are saved as local jobs so the dashboard history,
CLI history, comparisons, and reruns can keep working after a browser
refresh or process restart. A saved analysis can include:

- the uploaded audio artifact, stored as a per-job sidecar;
- the job metadata and settings used for that run;
- result JSON, including acoustic measurements, timeline data,
  transcript data when transcription was enabled, summaries, evidence
  status, and rendered chart payloads;
- the display label and original filename.

When the optional WeSpeaker runtime and model are available, a completed web
analysis may also contain `speaker-embedding.json` in its job directory. This
private, model-versioned sidecar powers the self-similarity trajectory. It is
not included in job, session, or trajectory JSON responses; those endpoints
return derived cosine scores only. Sessions created without the optional model
have no sidecar and otherwise behave normally.

Speaker references are stored separately as enrollment JSON files. An
enrollment contains the normalized embedding, model name/version,
source path and source sha256 for provenance, and creation timestamp.
It does not keep a copy of the source reference audio after enrollment.

Whisper and WeSpeaker model files may also be cached locally when you
enable those optional features. Those caches are model artifacts, not
recordings or results.

## Where it lives

For local `make dev-serve` or CLI use, jobs, enrollments, and lightweight
practice summaries share the platform data directory reported by
`platformdirs.user_data_dir("vocal-analyzer")`.
On many desktop systems this is a user-scoped application-data folder
such as `~/Library/Application Support/vocal-analyzer` on macOS or
`~/.local/share/vocal-analyzer` on Linux.

Small whole-file stores (`config.toml`, `preferences.json`, and practice
summaries) are replaced atomically after their new contents are flushed. An
interrupted save therefore keeps the previous complete file instead of leaving
a partially written document. This protects file integrity; it is not a backup
or a substitute for free disk space and writable storage.

For Docker, the same paths are mapped to persistent volumes. The
important one is `vocal-data` mounted at `/data`, which holds completed
web sessions and speaker enrollments. `vocal-config` stores config and
`vocal-cache` stores downloaded model files.

## Lifecycle and deletion

A completed session remains on disk until you delete it or remove the
underlying data directory/volume. The application currently does not
apply an automatic age-based retention policy.

Live microphone preview has two storage paths:

- **Discard** clears the realtime session and removes temporary audio;
  it does not create a saved history entry.
- **Stop** writes the captured audio to a WAV file and submits it
  through the same job pipeline as an uploaded file. From that point on,
  storage and deletion behave like any other completed dashboard
  session.

Preview packets and rolling live metrics are not saved as
`AnalysisResult` records. The saved report is the final batch analysis,
not the transient live display.

In the dashboard, deleting a saved session calls
`DELETE /api/v1/sessions/{session_id}`. That removes the job record and
its per-job artifacts, including the uploaded audio sidecar, result JSON, and
any private session-embedding sidecar. The session-index entry is removed
first, so a deleted session disappears immediately; if reclaiming the files
themselves transiently fails (for example, a file locked by another program),
a background sweep finishes the cleanup at the next server start or daily
maintenance run.

Speaker enrollments can be removed with the web/API reference delete
endpoint or by deleting the enrollment JSON from the local data
directory. Deleting an enrollment removes the embedding metadata; it
does not delete any completed analysis that previously used that
reference.

Docker users can remove all application state with `docker compose down
-v`. That deletes sessions, enrollments, config, and model cache
volumes, so use it only when you really want a reset.

## Exporting your data

You can export a completed result from the dashboard history row, or by
saving the JSON returned from `GET /api/v1/sessions/{session_id}`. The
original uploaded audio for a saved session is available from the
history row's audio download action or from
`GET /api/v1/sessions/{session_id}/audio`. There is no one-click bulk
export in the dashboard yet.

CLI output formats (`--format json`, `--format md`, and `--format html`)
write analysis results wherever you choose. Those exported files are
separate from the dashboard history and are not removed when a web
session is deleted.

## Remote deployment risks

The default Docker Compose port is bound to `127.0.0.1`, so the service
is intended for local use. If you expose it to a LAN or the internet,
you are responsible for the missing production controls: authentication,
TLS termination, authorization, rate limiting, disk quotas, backups, and
host-level encryption-at-rest if you need it.

Do not expose the app directly on a public network. Put it behind an
authenticating reverse proxy and treat uploaded recordings, result JSON,
transcripts, and speaker embeddings as sensitive local data.

## Deferred improvements

The storage lifecycle is explicit, but a few privacy affordances remain
future work:

- configurable automatic retention, such as deleting sessions older than
  a chosen age or keeping only the most recent N sessions;
- bulk export and bulk delete for dashboard history;
- clearer disk-usage reporting for saved sessions and model caches;
- explicit OpenAPI response annotations for structured non-2xx errors,
  including upload limits, missing sessions, duplicate references, and
  unavailable neural dependencies.

These are intentionally deferred rather than implied by the current
local-first implementation.
