# Durable job lifecycle

Job IDs use all 128 bits of a UUID. `JobStore.create` reserves an ID with an
exclusive SQLite INSERT before creating its metadata or any audio sidecar.
Callers copy/upload audio only after that reservation succeeds, and delete the
reserved job on rejected uploads or failed copies. Duplicate IDs fail without
touching the existing job's files.

A new upload or rerun starts queued. A finalized realtime take may start held,
awaiting Save (submit) or Discard (delete). Submission reserves a new integer
`attempt` in SQLite before handing the worker to the executor:

```
held / error → queued → transcribing / analyzing → done / error
```

Workers carry their submitted attempt throughout execution. Every progress and
terminal write checks the row and its attempt under SQLite's `BEGIN IMMEDIATE`
writer reservation, then uses an `UPDATE ... WHERE id = ? AND attempt = ?`.
Missing rows or mismatching attempts are silent no-ops, with no event published
and no blob written. Optional embedding writes hold the same reservation while
checking the attempt and writing the sidecar. The reservation also serializes
these writes against retries and deletion across threads and processes.

The watchdog changes a stale active job to error and invalidates its attempt.
Startup reconciliation errors abandoned active jobs; subsequent submission
advances the persisted attempt. A worker that later returns cannot overwrite a
newer attempt's progress, result, terminal state, or embedding, even if a fresh
store instance has opened the database. A deleted row cannot be resurrected.
Executor submission failures mark only the newly reserved attempt as errored.

Completion persists result and done status in one store operation. Progress and
terminal metadata changes do not load or reserialize an existing result; the
completion result is serialized once. Before each blob replacement, an atomic
undo journal records the prior contents. A commit marker is written in the
same SQLite transaction as the row. Under the writer reservation, opening a
store or beginning a transaction restores journals without a committed marker
and discards committed journals. Unique journal IDs keep cleanup from touching
a later writer's transaction. Rebuild-index recovers against the old database
before replacing it. This covers process termination before and after commit;
it does not claim storage-device power-loss guarantees beyond the filesystem
and SQLite durability settings.

Migration prefers existing job blobs over legacy history rows and retires
`history.json` to `history.json.retired` only after a successful index rebuild.
Deletion receipts survive index loss and incomplete directory cleanup, so
later rebuilds cannot reimport deleted legacy sessions. Deletion reclaims both
the managed job directory and the legacy `sessions/<id>` directory. Audio
routes resolve paths and serve only files contained in the configured data
root. CLI analysis keeps a managed copy by default; `--no-save-audio` stores no
audio reference.
