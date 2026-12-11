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
- **Unfinished `jobs`:** Holds recordings without a saved session (failed, canceled, interrupted, queued, running, or held Practice takes) with their job row, provenance, session ID, and audio reference. Completed jobs are omitted because their session rows carry the recording.
- **Full vs. selective export:** Full exports include all preferences, settings, and jobs. Selective exports (`exportArchive(ids)`) include only the selected sessions, their audio, and their speaker vectors, with empty default preferences and no jobs or other settings.
- **Older archive versions:** `readArchive()` (`archive-format.ts`) and the installed reader accept versions 1–4 (version 3 stored `session.result` inline; version 1 had no `jobs`). Both rehydrate version-4 report artifacts into `session.result` before row validation and pass older provenance rows through the IndexedDB v5 migration rule, rejecting invalid provenance with `PROVENANCE_INVALID`. Builds supporting only versions 1–3 reject version-4 archives as unsupported.

## Installed server endpoints

- **Export (`GET /api/v1/backup`):** Implemented in `src/vocal_analyzer/web/backup_api.py` and `src/vocal_analyzer/storage/backup_archive.py`. Includes saved sessions (audio, `recordId`, `editedTranscript`), unfinished analyses as `jobs`, `preferences.json`, `app-config`, `speaker-references`, `speaker-embeddings`, and unattached `practice-record:<id>` entries. Stages the file under `backup-staging`, streams it, and removes the staged file on response end or client disconnect. Serialized to one export/restore at a time (`409 backup_busy`).
- **Restore (`POST /api/v1/backup/restore`):** Implemented in `src/vocal_analyzer/web/backup_restore.py`. Accepts versions 1–4 (`422 archive_version_unsupported` for newer versions). Validates every row before writing, adds missing sessions/jobs (unfinished jobs become errored jobs to retry)/practice records/speaker references without overwriting existing ones, replaces accepted `preferences.json` sections and `config.toml` scalar settings, and journals the operation in `last-restore.json` so failures or `POST /api/v1/backup/restore/undo` roll back cleanly. Sessions without a label take their filename.

## Browser restore rules (`restoreArchive`)

Reached via `DeviceOperations.restoreBackup` (`restore.ts`):

- **Resource bounds:** Total archive ≤ 2 GiB, manifest envelope ≤ 16 MiB, single artifact ≤ 128 MiB (bounds single-artifact SHA-256 buffer allocation), collection count ≤ 10,000, metadata depth ≤ 80.
- **Validation and publication:** Validates all schemas, references, lengths, and hashes before staging any blob. Publishes all accepted sessions, jobs, practice records, speaker references/vectors, replaced preferences/settings, and the undo journal in one transaction after every blob is durable. Quota or validation errors leave existing data untouched.
- **Job status normalization:** Failed or canceled jobs retain their error. Queued, running, or held jobs restore as errored with `NOT_ANALYZED` so Recordings displays them as `"Couldn't finish"` with **Try again** (take recovery inspects held jobs only at startup).
- **Duplicates and tombstones:** Duplicate IDs fail with `ARCHIVE_DUPLICATE` and tombstoned IDs with `SESSION_DELETED` by default; `{duplicates: 'skip'}` (used by Settings) skips and counts them in `skipped`. Deleting a session, practice record, or speaker reference writes a tombstone that blocks re-import from backups of any age (restoring into a fresh browser profile re-imports previously deleted recordings). Existing local sessions, practice records (matched by ID), and speaker references (matched by name + enrollment time) are never overwritten.
- **Settings and preferences:** Replaces only preference sections present in the backup that differ from the local effective value (incrementing preference revision; never pinning current defaults into storage). Restores valid `goal_profile`, `show_classification`, `pitch_range`, `formant_mode`, and `sibilant_method` values (`restore-settings.ts`), ignoring invalid or unknown keys.
- **Dry run (`{dryRun: true}`):** Runs all checks in a read-only transaction and returns `{added, skipped, replaced}` matching installed `?dry_run=true`.

## Restore journal and 60-second undo

Browser restore writes a version-1 `last-restore` journal row in the preferences store within the restore transaction (excluded from exports; overwritten by subsequent restores). It records `applied_at`, added session/job/practice-record IDs, added speaker references (`name`, creation time), `replaced` keys, and before/after preferences and config.

`DeviceOperations.undoRestore` runs in one transaction:

- Removes added sessions (with jobs, summaries, and audio, writing **no** tombstones so the backup can be restored again), added jobs, practice records, and speaker references.
- Restores each replaced preference section or setting that still holds the value written by the restore; values edited by the user after the restore stay untouched and are listed in `kept`.
- Deletes the journal and returns `{removed: {recordings, practice_records, speaker_references}, kept}`.
- Fails without mutating state when no journal exists (`404 RESTORE_UNDO_UNAVAILABLE`), when the journal version mismatches (`409`), or more than 60 s after `applied_at` (`409`, deleting the expired journal).

## Native CLI reports

CLI `analyze` JSON, Markdown, and HTML outputs do not carry full audio blobs or backup metadata; browser restore accepts `.vab` archives only. Shared `SessionArchive` v1 remains the interchange descriptor extended by `.vab`.
