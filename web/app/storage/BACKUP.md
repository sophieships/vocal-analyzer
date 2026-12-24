# Backup archive format and restore semantics

Both the installed server and the browser version export and restore `.vab` backups. The underlying browser store is described in [`README.md`](README.md). Backups contain personal recordings and must be stored privately; downloadable model packages are excluded because they can be reinstalled.

## Binary envelope (`.vab`)

`exportArchive()` (`interchange.ts`) emits media type `application/vnd.vocal-analyzer.backup` (`.vab` extension). Binary envelope version 1 consists of:

1. Eight ASCII bytes: `VABAK001`.
2. A 4-byte big-endian unsigned manifest-envelope length.
3. UTF-8 JSON `{body, sha256}`, where `body` is the serialized manifest string and `sha256` hashes its exact UTF-8 bytes.
4. Contiguous artifact bytes in manifest order.

## Manifest (version 4) and backward compatibility

The manifest carries `format: "vocal-analyzer-backup"`, `version: 4`, `sessions`, `jobs`, `preferences`, JSON `settings`, and `artifacts` (each with ID, byte length, media type, and SHA-256).

- **Separate report artifacts:** Each session's analysis report is stored as its own compact `application/json` artifact referenced by `resultId` (rather than inline on `session.result`), keeping the manifest below its 16 MiB cap for libraries of any size. A session saved without an analysis has `resultId: null` and loads with `session.result = null`.
- **Edited transcripts:** Sessions with user-edited transcripts carry `editedTranscript` (`EditedTranscript` contract, matching installed `edited-transcript.json`). Both readers reject a backup with a malformed `editedTranscript`.
- **Unfinished `jobs`:** Holds recordings without a saved session (failed, canceled, interrupted, queued, running, or held Practice takes) with their job row, provenance, session ID, and audio reference.
- **Unfinished reruns.** A retry can replace its source and inherit edits or a Practice link only when the verified stored audio matches in both archive entries. A skipped local source must also match the archived ID, timestamp and stored audio bytes before a retry or reference can use it. An invalid backup reference leaves that goal’s existing local reference in place. The original upload hash can differ after conversion or trimming. A verified retry with `edited` reads the current edits. A retry with a missing, deleted or mismatched source analyzes its own recording independently.
- **Rerun dates.** Version 4 job rows may include `requested_at`, an ISO 8601 UTC instant with up to six fractional digits. Older readers ignore this additive field. The recording date remains in `job.timestamp`. Older browser exports use `job.created_at` for the request. Older installed exports use it for the recording date, so their requests have unknown times. The latest known request wins, with the lexicographically larger job ID breaking exact ties. Unknown requests rank before known ones and use completion order among themselves.
- **Finished recordings.** A completed job normally has a session. If the session row is missing or null, export builds the archive entry from the job and any surviving summary. It includes the audio and any report the job still holds. When a session lacks only its report, export takes the report from the single completed job with matching session and audio IDs. It keeps the session’s metadata and edits. Conflicting matches stop export. Without a report, the recording restores with `resultId: null`. If the audio is missing, export stops and names the recording.
- **Full vs. selective export:** Full exports include all preferences, settings, and jobs. Selective exports (`exportArchive(ids)`) include only the selected sessions, their audio, and their speaker vectors, with empty default preferences and no jobs or other settings.
- **Older archive versions:** `readArchive()` (`archive-format.ts`) and the installed reader accept versions 1–4 (version 3 stored `session.result` inline; version 1 had no `jobs`). Both rehydrate version-4 report artifacts into `session.result` before row validation. The browser export and restore paths (`session-provenance.ts`) pass older provenance rows through the IndexedDB v5 migration rule and reject invalid provenance with `PROVENANCE_INVALID`. Builds supporting only versions 1–3 reject version-4 archives as unsupported.

## Installed server endpoints

- **Export (`GET /api/v1/backup`):** Implemented in `src/vocal_analyzer/web/backup_api.py` and `src/vocal_analyzer/storage/backup_archive.py`. Includes saved sessions (audio, `recordId`, `editedTranscript`), unfinished analyses as `jobs`, `preferences.json`, `app-config`, `speaker-references`, `speaker-embeddings`, and unattached `practice-record:<id>` entries. Stages the file under `backup-staging`, streams it, and removes the staged file on response end or client disconnect. Serialized to one export/restore at a time (`409 backup_busy`).
- **Restore (`POST /api/v1/backup/restore`):** Implemented in `src/vocal_analyzer/web/backup_restore.py`. Accepts versions 1–4 (`422 archive_version_unsupported` for newer versions). Validates every row before writing, supports `?dry_run=true` returning `{added, skipped, replaced}`, adds missing sessions, jobs (unfinished jobs become errored jobs to retry), practice records, and speaker references without overwriting existing ones, replaces accepted `preferences.json` sections and `config.toml` scalar settings, and journals the operation in `last-restore.json` before the first write (see below). Sessions without a label take their filename.

## Browser restore rules (`restoreArchive`)

Reached via `DeviceOperations.restoreBackup` (`restore.ts`):

- **Resource bounds:** Total archive ≤ 2 GiB, manifest envelope ≤ 16 MiB, single artifact ≤ 128 MiB (bounds single-artifact SHA-256 buffer allocation), collection count ≤ 10,000, metadata depth ≤ 80.
- **Validation and publication:** Validates all schemas, references, lengths, and hashes before staging any blob. Publishes all accepted sessions, jobs, practice records, speaker references/vectors, replaced preferences/settings, and the undo journal in one transaction after every blob is durable. Quota or validation errors leave existing data untouched.
- **Job status normalization:** Failed or canceled jobs retain their error. Queued, running, or held jobs restore as errored with `NOT_ANALYZED` so Recordings displays them as `"Couldn't finish"` with **Try again** (take recovery inspects held jobs only at startup).
- **Duplicates and tombstones:** Duplicate IDs fail with `ARCHIVE_DUPLICATE` and tombstoned IDs with `SESSION_DELETED` by default; `{duplicates: 'skip'}` (used by Settings) skips and counts them in `skipped`. Deleting a session, practice record, or speaker reference writes a tombstone that blocks re-import from backups of any age (restoring into a fresh browser profile re-imports previously deleted recordings). Existing local sessions and practice records (matched by ID) and existing local speaker references (matched by `name` alone) are never overwritten. Speaker-reference tombstones are keyed by `(name, enrollment time)`, so a reference enrolled at a different time under the same name bypasses an earlier tombstone when no local reference currently holds that name.
- **Settings and preferences:** Replaces only preference sections present in the backup that differ from the local effective value (incrementing preference revision; never pinning current defaults into storage). Restores valid `goal_profile`, `show_classification`, `pitch_range`, `formant_mode`, and `sibilant_method` values (`restore-settings.ts`), ignoring invalid or unknown keys.
- **Dry run (`{dryRun: true}`):** Runs all checks in a read-only transaction and returns `{added, skipped, replaced}` matching installed `?dry_run=true`.

## Restore journal and 60-second undo

Both builds record a restore journal (version 2 in both; the browser also reads its version 1, which names no restore and so cannot be undone) containing `applied_at`, added session/job/practice-record IDs, added speaker references (`name`, creation time), `replaced` keys, and before/after preferences and config (excluded from exports; overwritten by subsequent restores):

- **Installed server (`last-restore.json` in the data root):** Written whole before the first mutation so crashes, kills, or power loss leave a recoverable record. At startup (before serving requests) and before the next restore:
  - An interrupted (`applying`) journal rolls back using the same rule as Undo: removes added items, restores each replaced preference section and setting that still holds the restored value, keeps and logs any value changed externally (for example via the CLI while the server was down), and removes the journal.
  - An `applied` journal past the 60 s window is removed while keeping everything the restore wrote.
  - A journal written by a newer schema version is logged and left in place untouched.
  - A legacy journal from a build prior to field-level tracking is removed (an `applied` legacy journal counts as expired; an interrupted one restores the saved preferences and config files whole).
- **Browser (`last-restore` row in the preferences store):** Written atomically inside the restore transaction.

The installed server takes the backup mutex before the preferences lock. It copies the audio first, then merges the offered sections into the latest preferences and rewrites the journal with the actual before and after values while holding the preferences lock. Undo checks for later edits and writes surviving links under the same lock.

In the browser, a rerun or deletion that moves or clears a goal reference advances the preferences revision once. After the transaction commits, the current tab and its peers refresh the preferences they use for edits.

When a restored retry replaces a recording already on the device, the replacement becomes local. The journal drops the retry from its added jobs and updates goal references in both preference snapshots. The browser does this in the completion transaction. The installed server serializes replacement with Undo and writes the journal before retiring the source. If the write fails, the source remains available and startup retries the transfer.

Undo (`POST /api/v1/backup/restore/undo` on installed; `DeviceOperations.undoRestore` in browser) runs the same rule:

- Removes added sessions (with jobs, summaries, and audio, writing **no** tombstones so the backup can be restored again), added jobs, practice records, and speaker references.
- Restores each replaced preference section or setting that still holds the value written by the restore; values edited after the restore stay untouched and are listed in `kept`. On the installed server, `config.toml` is removed if none existed before the restore and the restored config equals the defaults.
- Deletes the journal and returns `{removed: {recordings, practice_records, speaker_references}, kept}`.
- Fails without mutating state when no journal exists (`404 restore_undo_unavailable` / `RESTORE_UNDO_UNAVAILABLE`) or when a newer-version journal cannot be read (`409`). In the browser, `undoRestore` takes the `restore_id` its restore returned and also fails with `409`, leaving the journal in place, when another tab has restored a backup since. Fails with `409` (`"This restore is kept and can no longer be undone."`) and **deletes** the journal when more than 60 s have elapsed since `applied_at` or when `applied_at` is missing or unparseable.

## Native CLI reports

CLI `analyze` JSON, Markdown, and HTML outputs do not carry full audio blobs or backup metadata; browser restore accepts `.vab` archives only. Shared `SessionArchive` v1 remains the interchange descriptor extended by `.vab`.
