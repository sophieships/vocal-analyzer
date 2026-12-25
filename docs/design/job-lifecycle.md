# Durable job lifecycle

Job IDs use all 128 bits of a UUID. `JobStore.create` reserves an ID with an
exclusive SQLite INSERT before creating its metadata or any audio sidecar.
Callers copy/upload audio only after that reservation succeeds, and delete the
reserved job on rejected uploads or failed copies. Duplicate IDs fail without
touching the existing job's files.

A new upload or rerun starts queued. A finalized realtime take may start held,
awaiting Save (submit) or Discard (delete). Restore, CLI `analyze` and `migrate`
create finished sessions (done) and unfinished analyses (error). Submission
reserves a new integer `attempt` in SQLite before handing the worker to the
executor. The main path is
held / error → queued → transcribing → analyzing → done / error.

Every status change goes through `JobStore.advance`, a compare-and-set on the
row's status and attempt that admits only the edges in `EDGES`
(`storage/job_rows.py`); `JobStore.create` admits only the statuses in
`INITIAL`. `scripts/dump_job_edges.py` draws both below, and
`make check-contracts` fails when the diagram and the table differ:

<!-- job-edges:begin -->
```mermaid
stateDiagram-v2
    [*] --> queued
    [*] --> held
    [*] --> done
    [*] --> error
    queued --> queued
    queued --> transcribing
    queued --> analyzing
    queued --> error
    held --> queued
    held --> error
    transcribing --> transcribing
    transcribing --> analyzing
    transcribing --> done
    transcribing --> error
    analyzing --> analyzing
    analyzing --> done
    analyzing --> error
    done --> error
    error --> queued
    error --> held
    error --> error
```
<!-- job-edges:end -->

A job stays queued while its worker loads the audio. A re-run with edited words
skips transcription and goes from queued to analyzing. A self-loop is a progress
write, which keeps the status. A move to error always takes a new attempt.
Re-finalizing a take whose audio is missing moves the job to error, from any
status, until the audio is copied back, then to held or queued. Only
`migrate --rebuild-index` inserts a row in another status, through
`JobStore.reindex`, because it restores the row of a job blob that already
exists.

Workers carry their submitted attempt throughout execution. Every progress and
terminal write checks the row's status and attempt under SQLite's `BEGIN IMMEDIATE`
writer reservation, then uses an
`UPDATE ... WHERE id = ? AND status = ? AND attempt = ?`.
Missing rows or mismatching attempts are silent no-ops, with no event published
and no blob written; a worker whose attempt no longer matches the row is called
fenced. The reservation serializes these writes against retries and deletion
across threads and processes. Publishing the optional speaker embedding holds
the same writer reservation from the attempt check through the atomic file replace.

The watchdog changes a running job (transcribing or analyzing) with no progress
write for 30 minutes to error, and invalidates its attempt. A queued job is waiting
for a worker, so the watchdog errors it only when no worker in this process holds
its attempt: its submit raised after the move to queued. The flip is guarded on
the status, attempt and `updated_at` the sweep read, so a worker that writes
progress, finishes or is retried after the sweep's read keeps its job.
Startup reconciliation errors abandoned active jobs; subsequent submission
advances the persisted attempt. Held jobs are the exception: an error status
would leave the WAV with no route that removes it, so the watchdog deletes a job
that has been held for 30 minutes (`WATCHDOG_TIMEOUT_SECONDS`) together with its
audio, and startup reconciliation deletes every held job. The watchdog sweep runs
when a job or session API route is called, at most once every
`WATCHDOG_MIN_SWEEP_INTERVAL_SECONDS` (30 s), so a held job outlives the 30
minutes until the next sweep. Both deletes apply
only while the row is still held, so a Save that has just queued the job keeps
its audio. The errored-job retention sweep matches the scanned row's status,
attempt, and `updated_at` before deleting it and reclaiming its audio. The
realtime side of held takes is in
[the realtime API](../api/realtime.md#held-takes). A worker that later returns cannot overwrite a
newer attempt's progress, result, terminal state, or embedding, even if a fresh
store instance has opened the database. A deleted row cannot be resurrected.
Executor submission failures mark only the newly reserved attempt as errored.

A completed rerun replaces its source session after its `done` write
([ADR 0004](../adr/0004-provenance-stamp.md)). After startup reconciliation, the
boot sweep `finish_rerun_replacements` uses the indexed `rerun_of` column to
find a saved original or multiple completed reruns of the same recording.
The newest request inherits the practice record, edited transcript and
reference selections before the older sessions are deleted. A failed
preferences write leaves those sessions in place for the next startup.

An explicit deletion records the session ID in `deleted_jobs` before clearing
its reference selections. If the preferences write fails, startup retries
the cleanup for confirmed deletions. A missing index row alone does not
clear a selection.

Completion persists result and done status in one store operation. Progress and
terminal metadata changes do not load or reserialize an existing result; the
completion result is serialized once. Each blob goes to disk through
`atomic_write_text` (temporary file, fsync, rename), and its row commits
afterward, so a process that dies mid-write leaves a complete older blob or a
complete newer one, never a truncated file. A crash between the blob write and
the row commit leaves a newer blob under an older row; `migrate --rebuild-index`
reconstructs the row from the blob. Deletes are the other way round: the row
commits before any filesystem work, so the residue is a directory with no row,
invisible to readers and reclaimed by the orphan sweep. The sweep reclaims a
rowless directory only when it carries the `.delete-intent` marker that the
delete writes before its row commit. A delete that cannot write the marker
fails before the commit and leaves the job intact; the sessions API reports it
as `session_delete_failed`. SQLite overwrites the deleted row, and
each delete and orphan sweep then empties `jobs.db-wal`, whose older page copies
still hold the file name and label. An open read or write elsewhere, or a
full disk, postpones that to the next delete or sweep.

Migration prefers existing job blobs over legacy history rows. Deleting a
session drops its `history.json` row after the row commit, so a failure leaves
a row whose receipt keeps rebuilds from importing it. The job store renames
`history.json` to `history.json.retired` once every row it holds has a live
job: after a delete, in the startup sweep, after `migrate` and after a
successful index rebuild; rows of deleted sessions are dropped first.
Deletion receipts survive index loss and incomplete directory cleanup, so
later rebuilds cannot reimport deleted legacy sessions. Deletion reclaims both
the managed job directory and the legacy `sessions/<id>` directory. Audio
routes resolve paths and serve only files contained in the configured data
root. CLI analysis keeps a managed copy by default; `--no-save-audio` stores no
audio reference.

`migrate --rebuild-index` keeps the original database by renaming `jobs.db` and
its `-wal` and `-shm` files to `.bak`, builds a new `jobs.db`, and drops the
`.bak` files only after success. A rebuild first puts back any `.bak` files a
stopped run left. If `jobs.db` and `jobs.db.bak` both exist, the stopped run had
opened its new database, so the current files are deleted before the `.bak`
files go back; if `jobs.db` is absent, the run stopped inside the backup loop
and a current `-wal` or `-shm` file without a `.bak` is an original and stays.
The rebuild then runs as usual. A `.bak` file that cannot be put back stops the
rebuild with an error before it backs anything up, so a backup is never
overwritten. A server holds a shared `flock` on `<root>/server.lock` from
startup, before anything opens `jobs.db`, until shutdown, and the rebuild takes
it exclusive: a rebuild refuses while a server is running on its root, and a
server refuses to start while a rebuild runs. On Windows `msvcrt` has only
exclusive locks, so there two servers on one root also exclude each other.

Durability scope: a process crash at any step converges as described above.
Every atomic write and directory creation in `storage/` also fsyncs the parent
directory (`fsync_directory` in `storage/atomic.py`), so after a kernel panic or
power loss a rename or new job directory survives once that fsync has returned.
Losing a write still inside the operating system's flush window is out of scope:
on macOS a plain `fsync` does not flush the drive cache, and the store does not
use `F_FULLFSYNC`.
