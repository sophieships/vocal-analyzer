# Browser persistence

`openBrowserStore()` requires IndexedDB, Origin Private File System (OPFS), Web Crypto, and BroadcastChannel in a secure context. Opening the store exercises IndexedDB and OPFS access. The release matrix must verify these capabilities on each supported browser and private-browsing mode. `storageUsage(true)` requests persistent storage and reports the actual grant or denial; best-effort storage can be evicted by the browser. Users should export backups of recordings they want to keep.

The version-2 IndexedDB database creates seven stores in its upgrade transaction: sessions, jobs, tombstones, preferences, settings, models, and staging. The version-1 → version-2 migration adds explicit audio media types, using an empty MIME type for existing artifacts whose original type was unavailable. Future database versions use the same upgrade boundary. Connections close on `versionchange`; blocked upgrades return `STORAGE_BLOCKED`. Writes request strict IndexedDB durability. OPFS artifact names are opaque UUIDs under the database-named directory.

A recording is registered as staging before its OPFS stream opens. The stream closes before the job transaction references the artifact. Completion checks the owning job lease, generation, and session tombstone in the transaction publishing the report. Completion is immutable. A cancelled or failed job retains its audio for retry. Deletion writes the session tombstone and removes associated jobs atomically before collecting their unreferenced audio. Recovery inventories OPFS keys before checking authoritative references and staging leases. Garbage collection deletes a file only when the database recorded an intent to delete it: a `garbage` staging record (session or model deletion, a discarded or replaced write) or an expired `writing` record (an abandoned write). Garbage metadata is deleted after successful file removal. A writer that resumes after its expired lease fails to publish with `WRITE_INTERRUPTED` and discards its own file. A file with neither a row nor a staging record is never deleted: it is what remains of every recording when IndexedDB is lost while OPFS survives. `BrowserStore.unindexedFiles` lists those files after each collection; there is no rebuild of sessions from them yet, because reports and provenance live only in IndexedDB. Startup expires abandoned analysis claims and collects staging writes older than one hour. Recovery preserves recordings for interrupted jobs.

Preference reads return `{revision, value}`. Writes require the observed revision and increment it inside the same transaction. A mismatch raises `PREFERENCES_CONFLICT` with HTTP-equivalent status 409; callers refresh while retaining unsaved user intent. Patches merge display fields and per-surface display fields, replace per-metric target overrides, and use null to clear a target or surface override. The shared preference validator checks target bound ordering and canonical layout catalog legality on reads, edits, and imports. BroadcastChannel events invalidate peer views; IndexedDB owns write ordering.

Saved sessions reuse the generated `Session`, `AnalysisReport`, and `AnalysisSettings` validators. Each saved result carries an immutable snapshot of settings, resolved config, profile, runtime identity, and model content hashes. JSON settings include app config, practice records, and speaker-reference embeddings with their model and preprocessing identities. Downloaded model blobs have independent deletion and SHA-256 verification.

## Backup format

`exportArchive()` returns `application/vnd.vocal-analyzer.backup`; use the `.vab` extension. The binary version-1 envelope consists of:

1. Eight ASCII bytes `VABAK001`.
2. A four-byte big-endian unsigned manifest-envelope length.
3. UTF-8 JSON `{body, sha256}`. `body` is the serialized manifest string, and `sha256` hashes its exact UTF-8 bytes.
4. Contiguous artifact bytes in manifest order.

The manifest contains `format: "vocal-analyzer-backup"`, `version: 1`, sessions with provenance/audio references, preferences, JSON settings, and artifacts with identity, byte length, media type, and SHA-256. A full backup contains all preferences and settings. A selective export (`exportArchive(ids)`) contains only the selected sessions, their audio and their speaker vectors; its preferences are the empty default and it has no other settings. Backups contain personal recordings and should be stored privately. Downloaded model packages can be installed again and are excluded from backups.

SHA-256 validation reads one artifact into memory at a time; the 128 MiB per-artifact limit bounds its byte-buffer allocation. The real-browser release matrix must measure peak memory before raising this limit.

Import bounds total size (2 GiB), manifest envelope (16 MiB), artifact size (128 MiB), collection counts (10,000), and metadata depth (80). It validates every schema, reference, length, and hash before staging any blob. One database transaction publishes accepted sessions, settings, and preferences after every accepted blob is durable. Duplicate session identities fail by default; `{duplicates: 'skip'}` preserves existing/deleted identities. Preference changes during staging abort publication with a revision conflict. Quota or validation failures preserve existing data. Import into a fresh browser profile restores an intentionally deleted recording.

## Existing native exports

The web History JSON action exports the shared `Session` payload through `ApplicationOperations.exportSession`; it contains report data. The CLI `analyze` command supports JSON, Markdown, and HTML reports. These report formats do not contain the recording and complete browser backup metadata required by `.vab`, so browser backup import accepts `.vab` version 1. Shared `SessionArchive` version 1 remains the report/audio-reference interchange descriptor; browser backups extend it with durable bytes, provenance, settings, hashes, and atomic multi-session publication.

## Verification

Run `npx tsx --test tests/test_web/browser-storage.test.ts` and `make web-typecheck web-build`. The focused suite exercises two IndexedDB connections using `fake-indexeddb`, a fault-injected blob repository, actual BroadcastChannel notifications, persistence reopen, cancellation/deletion fences, recovery, quota failures, preference conflicts, model deletion, corrupt imports, and backup round trips. Release validation must additionally exercise real IndexedDB/OPFS durability, private-mode capability behavior, browser termination, storage quota pressure, and multi-page use on the supported browser matrix.
