# ADR-0004: Stamp a top-level provenance block from the services layer

**Status:** Accepted

## Problem

Determining why a stored reading shows a given number requires knowing which estimator versions, settings, audio bytes, software revision, and profile produced it. Relying on implicit defaults (`"1"` when a key is absent), engine-only fields, or runtime-specific metadata fragments makes cross-runtime comparison and rerun tracking fragile.

## Decision

Every stored report (installed `jobs/<id>/result.json`, browser `session.result`) and CLI `--format json` output carries a top-level `provenance` object beside `analysis`, written by the services layer (`src/vocal_analyzer/pipeline.py:provenance_block` or `web/app/worker/saved-analysis.ts`) and never by `engine/`:

- **`method_versions`:** Explicit map of every key in `engine/method_versions.py` (no implicit omissions on new writes; pre-provenance browser sessions upgraded in IndexedDB v5 copy their legacy `analysis_method_version` map where absent keys mean `"1"`). `analysis.analysis_method_version` continues to be written for backward compatibility.
- **`analysis_settings`:** Effective settings dictionary (`max_formant_hz`, `optimize_formant_ceiling`, `formant_mode`, and related flags). Compare checks stored formant settings alongside method versions ([ADR 0013](0013-one-method-version-per-estimator.md)), falling back to top-level `analysis_settings` on older reports.
- **`input_sha256` and `stored_sha256`:** `input_sha256` hashes the original bytes supplied by the user **before** any browser decoding (FLAC/M4A → WAV) or over-length trim, so installed and browser runtimes agree for the same file. When analyzed bytes differ from input bytes, `stored_sha256` records the analyzed file's hash; otherwise it is `null`.
- **`runtime`:**
  - Installed: `{kind: "installed", package_version, revision, revision_source}` where `revision_source` is `build` (stamped into `vocal_analyzer/_build.py` by `scripts/hatch_build.py` or Docker build-arg), `git` (read once per process from `git rev-parse HEAD` in editable checkouts), or `none` (`revision: null`).
  - Browser reports use `kind: "browser"` and `runtime_id: "vocal-core-wasm"`. The existing `runtime_manifest_sha256` field holds the pinned WebAssembly module hash. `application_sha256` holds the release digest (`releaseId`), which includes the worker code. Both digests identify the analysis checkpoint.
- **`profile`:** The resolved `VoiceGoalProfile` at analysis time (key, effective bands after overrides, target directions, and raw overrides). Saved reports present under the *current* profile ([ADR 0010](0010-saved-reports-use-current-bands.md)), while `provenance.profile` preserves what was active during analysis.

### Rerun, date, and edited-transcript semantics

- **Rerun replacement and ordering:** The newest successful request wins (installed `requested_at`, browser `created_at`, [backup job row](../../web/app/storage/BACKUP.md) `requested_at`). The lexicographically larger job ID breaks an exact tie. Requests without a known time rank below dated ones and use completion order among themselves. It inherits the source label, Practice link and edited transcript, and keeps `rerun_of` in provenance. Failed or canceled requests leave the source intact.
- **Date preservation:** Reruns preserve the original take's date (`created_at` on installed, `timestamp` on browser); the request time stays separate from the recording date.
- **Edited transcripts:** Stored beside the report (`jobs/<id>/edited-transcript.json` on installed, `editedTranscript` on browser) without bumping `schema_version`. A rerun with `transcript_source=edited` analyzes the corrected words instead of Whisper, adds `transcript_source: "edited"`, `edited_word_count`, and `method_versions.transcript_edit` to `provenance`, and stamps `consumed_by: {method_version, job_id, at}` on the edited transcript so subsequent edits read as newer.

Engine results returned directly to `benchmarks/` omit `provenance`; benchmark runs record provenance in their own bundle `metadata.json`.

### Installed recovery

Workers and startup both call `replace_rerun_source`. The preferences lock serializes replacement with staging, deletion, reference changes and transcript edits.

1. A new request stores `rerun_state: "pending"` in its job input. After analysis finishes, a restart can retry the transfer while the original or an identified successor still exists. Without either, keep every surviving recording. Neither a missing file nor a deletion receipt shows why a recording disappeared.
2. Copy the Practice link and newest edited words from the surviving recordings, then move references. Each write can be retried. Older `replaced_source` markers may precede either copy, so check the other donors even when a marker exists.
3. Mark the winner `rerun_state: "inherited"` only after the copies and reference write succeed. Retire donors individually. A restart can finish retiring any that remain. Ordinary retirement leaves outstanding requests in place.
4. When the user deletes a recording, cancel its pending replacements in the same SQLite transaction, including pending siblings of a successor whose original has retired. A rollback keeps the rows. After commit, a late worker cannot recreate them, and the orphan sweep can reclaim any files left behind.

## Rejected options

- **Keeping separate provenance maps per runtime:** Rejected because consumers would need runtime-specific lookups to answer basic reproducibility questions.
- **Writing a separate provenance sidecar file:** Rejected because adding a third per-job file widens the atomic-write surface.
- **Hashing decoded/resampled audio samples:** Rejected because the hash would vary with decoder and resampler versions rather than identifying the user's input file.
- **Stamping provenance inside `engine/analyzer.py`:** Rejected because `engine → pipeline` violates [ADR 0002](0002-target-layering.md) layering and the engine does not own runtime identity or profile overrides.

## Verification

Installed and browser parity tests verify identical `method_versions` and `input_sha256` across WAV and FLAC fixtures (with browser `stored_sha256` non-null for FLAC only), rerun replacement/ordering, date preservation, and IndexedDB v5 migration.

## Revisit trigger

Adding model-dependent metrics whose provenance requires a structured `models[]` inventory inside `provenance` (already reserved in `web/app/storage/types.ts`).
