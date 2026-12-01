# 0003. Durable formats have one owner, an explicit version, numbered migrations and real-data fixtures

Status: accepted, 2026-10-24 (proposed 2026-10-23; revised after crosscheck rounds 1 and 2). Deciders: Sophie. Scenarios: S1, S3, S7, S8, S12.

## Context

`2026-10-23-architecture-design/data-model.md` §3: the result sidecar has five additive shapes under `schema_version "2"` (unchanged
since 2026-05-06); `jobs.db` has `user_version` 0 and gains columns through `_ensure_schema` ALTERs
(`storage/jobs.py:330–372`); `analysis_method_version` is a TEXT column holding JSON, NULL meaning "1";
`practice_records.json` is rewritten whole under a lock file; the browser side already has numbered
IndexedDB upgrades (2, 3, 4) and a two-version `.vab` reader. Lane 05: `storage/jobs.py` had 16 fix commits
in 90 days, `storage/store.ts` 18, `interchange.ts` 10.

## Decision

The policy in `2026-10-23-architecture-design/data-model.md` §4, points 1–8, with these concrete changes:

1. `jobs.db` gets `PRAGMA user_version` starting at 1 for the current 18-column table and a list of
   numbered migrations in `storage/jobs.py`; `_ensure_schema`'s ALTERs become migration 1 and are deleted.
   A migration runs inside one transaction and is idempotent; opening a database with a higher version
   raises a typed error the UI can show.
2. The owner table in `2026-10-23-architecture-design/data-model.md` §1 is the rule: only the owner module reads or writes the bytes of its
   format. Import direction alone cannot enforce that (a module anywhere can open a file), so two guards
   apply: the import contracts keep storage below the shells, and a writer-inventory test fails when a
   module outside `storage/` calls `atomic_write_text`, `locked_file` or opens a file under the data
   directory for writing. That test fails today at `web/practice_records.py:108, 309`,
   `web/preferences.py:470`, `cli/config.py:311`, `cli/migrate_cmd.py:163, 186` and `web/uploads.py:63`;
   each is a planned move (practice records to the practice record store, preferences and config writers into
   `storage/`, uploads into the job store's staging path, `migrate` into `storage/legacy_history.py`).
3. Blob `schema_version` stays `"2"` for additive changes. The next breaking change writes `3` (integer) and
   the reader accepts `"2"` and `3`. The writer's identity goes into the provenance block (ADR 0004) so the
   shape is recoverable without a bump.
4. Practice records move to a store with its own version (the planned `practice.db` on the installed side;
   the `settings` store keys plus `practice_tombstones` on the browser side are already versioned by the
   IndexedDB number).
5. Real-data fixtures gate every reader: the 31 snapshot sidecars (4 key sets), the 12 json-only rows,
   main's 18-key shape, the `.vab` v1 and v2 files, an IndexedDB v2 profile, and a `jobs.db` built from
   the pre-ALTER 12-column `CREATE TABLE` (the snapshot's database already has all 18 columns, so it
   cannot exercise migration 1 alone). The sidecars are committed only after redaction: 28 of the 31
   carry the maintainer's transcript text and all carry labels, so a redaction script replaces every string
   value under `transcript`, `label` and `filename` with a placeholder of the same length and keeps every
   key and number; the digests the tests pin are of the redacted files. The `.vab` substitutes contain
   fixture audio only and may be committed as they are; a real backup from the maintainer is never committed.
   Amended 2026-11-17: the committed sidecars for the four older key sets and the json-only rows
   are now written by the app versions that stored each shape, run on the public CMU ARCTIC and JFK
   clips (`tests/fixtures/storage/sidecars/README.md`): 11 jobs, 9 with a result, whose digests the
   pytest pins. Redacted numbers from the maintainer's recordings are no longer committed. The public
   clips do not produce four stored variants: a `null` per-vowel formant median in the transcript, a
   `null` aggregate `f3_median`, `extras.narrow_coverage`, and a `null` `transcript_status` beside a
   transcript.
6. `history.json` stays readable through `migrate` only (the import step) and is otherwise dead to the
   product; `JobStore.settle_legacy_history` is the one other reader: it drops deleted sessions' rows and
   retires the file once every row has a live job.

## Alternatives considered

- Bump `schema_version` on every added field. Rejected: readers already default missing fields; bumping
  would force five migrations that change no bytes and would still not say which build wrote the file.
- Replace `jobs.db` with a per-job index file. Rejected: the row is a cache over the blob and SQLite gives
  the list query; the problem is its migration discipline, not its existence.
- An ORM or Alembic. Rejected for one table of 18 columns; numbered functions are enough and keep the
  reader free of a framework.

## Scenario scoring

| S1 | S2 | S3 | S4 | S5 | S6 | S7 | S8 | S9 | S10 | S11 | S12 | S13 | S14 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| + | + | + | 0 | + | 0 | + | + | 0 | 0 | 0 | + | 0 | 0 |

## Sensitivity and tradeoff points

Sensitivity: S7 depends on the fixtures being real bytes; a synthetic fixture would pass a reader that fails
on the 3 oldest sidecars. Tradeoff: `user_version` makes a downgrade refuse to open the database (today it
silently opens and ignores unknown columns); the refusal is the safer failure for S3 and the cost is a
message.

## Risks and non-risks

Risk: the first migration runs on the maintainer's live database. Mitigation: the migration is tested on the
snapshot copy first (verification plan §4) and `migrate` can rebuild the index from blobs.
Risk: OS-crash durability is a separate decision; this ADR assumes process-death scope until Sophie
decides.
Non-risk: performance. 43 rows; the APFS fsync numbers measured for that decision bound the per-write cost.

## Assumptions

The browser's IndexedDB upgrade pattern (`database.ts:19–60`) is the model for the installed side; the
`tombstones` → `practice_tombstones` split in v4 shows it handles data moves, not only new stores.

## Falsifiable prediction

Opening a copy of `2026-10-23-architecture-design/data-snapshot/jobs.db` with the migrated code produces `user_version` 1, the same 43
rows with the same 18 columns, and `select * from jobs order by id` byte-identical to today's dump,
including `audio_path` (11 of the 31 recordings sit in the legacy `sessions/<id>/audio.wav` layout and
20 under `jobs/`, per `2026-10-23-architecture-design/data-snapshot/audio-inventory.txt`; a migration that rewrote the path would lose
track of 11 recordings). Opening the 12-column fixture produces the 18-column table and `user_version`
1; opening it twice changes nothing. Reading the 31 sidecars and main's 2 through the new reader produces
the same `AnalysisResult.to_dict()` as the reader on `3218a0d9` for every file (judge: a pytest that pins
the 33 JSON digests), and the 12 json-only rows load without a result and without raising.

## Revisit trigger

A second installed-app writer (sync, a second device) or a store that outgrows one SQLite file.

## Evidence

`2026-10-23-architecture-design/data-model.md` §3 tables; `storage/jobs.py:330–372, 418, 445–503, 789–833, 929–936, 1108`;
`database.ts:19–60`; `interchange.ts:16–17, 83, 110`; `2026-10-23-architecture-design/data-snapshot/audio-inventory.txt`; lane 05
`2026-10-22-architecture-recovery/05-history/bugfix_hotspots_90d.csv`; `2026-10-23-architecture-design/crosscheck/README.md` A7, U-C8.
