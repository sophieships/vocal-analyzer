# 0004. Every stored report carries an explicit provenance block, written by the services layer, read by both runtimes

Status: accepted, 2026-10-24 (proposed 2026-10-23; revised after crosscheck rounds 1 and 2). Deciders: Sophie. Scenarios: S1, S2, S4.

## Context

`2026-10-23-architecture-design/data-model.md` §3.3: the browser writes a provenance object when it creates a job
(`application/browser.ts:142–143`: the settings, the config, the catalog profile with the raw
preferences, `runtime {id, version}` and the model list), reads it back to build the worker task
(`browser.ts:104–109`) and copies it onto the session row when the job completes (`storage/store.ts:226–227`,
`StoredSession.provenance`, `storage/types.ts:7–19`). The report carries `runtime_sha256`, which is the
application bundle's hash (`worker/runtime.ts:135`, `manifest.application.sha256`); the runtime
manifest's hash is `runtime.version` (`application/browser-bootstrap.ts:140`). `.vab` archive rows carry
and validate the same object (`storage/interchange.ts:13, 63, 136, 147–149`). The installed report
carries `analysis_settings`, built by the shells and placed beside the analysis by `pipeline.py:286`, and
the method-version map inside the analysis, but no input hash and no application identity. Method
versions default to "1" by absence (`models/results.py:1310, 1521`; `storage/jobs.py:789–833`), so a build
that forgets to stamp writes the same bytes as "1". Readers of the current fields:
`summaries/presentation.py:81` (`headline_method_versions(result.analysis_method_version)`),
`web/results_view.py:73–76`, `spikes/praat_browser/compare.py:100–101` (exact comparison of the report's
top-level `analysis_settings` and `method_versions`).

Analysis has more entries than the two the first version of this ADR named (ADR 0002 lists them): the
server and the browser worker run `pipeline.run_analysis_pipeline`; the CLI calls the engine's
`analyze_file` or `analyze_sound`; the harness calls `analyze_file`, `analyze_sound` and
`analyze_workspace`. The installed server creates jobs from three sources, all of which reach
`analysis_runtime.submit_analysis_job_from_audio` (`:638`) or `_submit_analysis` (`:622`): uploads
(`web/uploads.py:63–69` streams the file to disk first), finalized live takes (`realtime_api.py:488`)
and held submits (`jobs_api.py:426`); a rerun (`sessions_api.py:506`) submits the stored session's audio.
The browser's over-length path converts and trims before it enqueues (`application/audio-length.ts:48`:
`firstSeconds(await analyzableFile(file))`), and `rerunSession` (`browser.ts:236`) re-enqueues the stored
audio, which is the converted WAV for FLAC and M4A uploads.

## Decision

Every stored report (the installed `jobs` blob and the browser's `session.result`) and the CLI's JSON
output carry a top-level `provenance` object beside `analysis`:

- `method_versions`: the map the engine writes to `analysis.analysis_method_version` today
  (`analyzer.py:910–927`, including the ceiling-search-dependent values at `:922–927`), copied with an
  explicit entry for every key in `engine/method_versions.py` (defaults made explicit). The engine field
  keeps being written as today, since `storage/jobs.py`, `presentation.py` and `compare.py` read it; a
  later ADR may retire it after every reader has moved, judged by the ADR 0003 round-trip fixtures.
  Amended 2026-10-25: a block that the browser's IndexedDB version-5 upgrade builds for a report saved
  before reports carried one copies that report's own `analysis_method_version` map, so a key the
  engine left at method 1 is absent; there, as in the engine field, a missing key means method 1.
  When that report's `analysis_method_version` is one string for all fields, the block gives every
  field path the analysis holds that version.
- `analysis_settings`: the same dict the shells build today.
  Amended 2026-12-02: Compare reads the stored formant settings beside the headline method
  versions. It reads `provenance.analysis_settings`, or the report's top-level `analysis_settings`
  when the report predates the block. A difference in a formant setting recorded in both readings
  has the same effect on the resonance headline as a method version change (ADR 0013).
- `input_sha256`: sha256 of the **bytes the user gave the app, before any conversion or trim**.
  Installed: computed in `submit_analysis_job_from_audio` from the file on disk when the job row is
  created, which covers uploads, live takes (the recorder's WAV is the input) and held submits; a rerun
  copies the original session's hash and records `rerun_of`. Browser: `startAnalysis` and
  `finalizeRecording` hash the `File` they receive before `analyzableFile` runs; the over-length retry
  in `startAnalysisWithinCap` passes the original file's hash with the trimmed file; `rerunSession`
  copies the stored session's hash. When the analyzed bytes differ from the input (browser FLAC/M4A
  decode, an over-length trim), `stored_sha256` carries the hash of the analyzed file; otherwise it is
  null. The two runtimes therefore agree on `input_sha256` for the same file.
  Amended 2026-10-30: a completed rerun replaces its source session. When the rerun finishes, the
  source session is deleted and the rerun's session takes over its label and practice-record link; a
  failed or cancelled rerun leaves the source as it was. `rerun_of` stays as provenance and may name a
  session that no longer exists. Installed: the replacement runs after the rerun's `done` write, so
  `jobs.db` indexes `rerun_of` (migration 4) and the boot sweep `finish_rerun_replacements`
  finishes the replacement for every done rerun whose source is still saved, after a crash between
  the two writes or a failed replacement. Each replacement step is skipped when already done.
  Extended 2026-11-08: a recording keeps one session after its reruns, the newest rerun
  request's, whatever order the reruns finish in. When rerun R of source S finishes: (1) a done rerun
  of S requested after R exists, so R is discarded; (2) S is saved, so R replaces it; (3) S is gone
  and done reruns of S requested before R exist, so R replaces them, taking the newest one's
  practice-record link and edited transcript and deleting all of them; (4) none of them is left,
  because the person deleted the recording, so R is discarded. Discarding deletes R the way the
  person's delete does (installed `store.delete(R, remember=True)`; browser tombstone plus
  `deleteSessionRows` in the `completeJob` transaction) and sends no notice. Request order: the
  installed rerun job records `requested_at` in its input when `rerun_session` creates it, since its
  `created_at` is the take's date; a retry keeps it. A rerun with no `requested_at`, made before
  this, counts as older than any that has it, and of two such reruns the later finisher wins. The
  browser rerun job's `created_at` is its request time. The installed rule runs in
  `replace_rerun_source`, which marks the winner `replaced_source` before it deletes anything, so a
  second run finishes a cut-short replacement and never discards the winner; the browser rule runs
  in `replaceRerunSource` inside `completeJob`'s transaction. Accepted limit, installed only: a
  discard runs after the `done` write, so a crash between the two leaves R listed.
  Amended 2026-11-04: a rerun keeps its take's date. The installed rerun job is created with
  the source job's `created_at`, and the browser rerun job with the source session's `timestamp`,
  so a rerun of a rerun keeps the first take's date. The analysis time stays in the job's
  `updated_at` (installed) and `created_at` (browser). Installed reruns made before this keep their
  own `created_at`; a startup sweep gives one whose inherited practice record is older the record's
  time, and a rerun with no record keeps its rerun date.
  Amended 2026-10-31: a session's edited transcript lives beside its report, in
  `jobs/<id>/edited-transcript.json` on the installed side (`storage/edited_transcripts.py`) and in the
  session row's `editedTranscript` in the browser; the report blob keeps schema `"2"`. A rerun with
  `transcript_source=edited` analyses those words instead of running Whisper, and its block adds
  `transcript_source: "edited"`, `edited_word_count` (the words Whisper did not write there) and
  `method_versions.transcript_edit`; a report analyzed with Whisper's words has neither field. The
  completed rerun takes the source's edited transcript over with the source, and sets its
  `consumed_by` to `{method_version, job_id, at}` when the rerun used it, `at` being when the rerun
  read the words; an edit saved after that reads as newer than the analysis. The installed rerun
  stores that time as `transcript_taken_at` in its job input, and a retry replaces it. A rerun that
  already has its own edited transcript keeps it.
- `runtime`: installed `{kind: "installed", package_version, revision, revision_source}`. A wheel or
  sdist built from a checkout gets the revision written into `vocal_analyzer/_build.py` by
  `scripts/hatch_build.py` (which stamps nothing today); the Docker builder has no `.git`
  (`hatch_build.py:30–31`) and passes the revision as a build argument. An editable install (the launchd
  service runs `.venv/bin/python` from `uv sync`, `scripts/install_service.sh:62, 130`, so a sync-time
  stamp would go stale after every merge) reads `git rev-parse HEAD` from the source tree once per
  process. `revision_source` is `build`, `git` or `none`, and `revision` is null for `none`. Browser:
  `{kind: "browser", runtime_id, runtime_manifest_sha256, application_sha256}` (today's `runtime.id`,
  `runtime.version` and `runtime_sha256`).
- `profile`: the **resolved** profile the pipeline received (`run_analysis_pipeline(profile=…)`, a
  `VoiceGoalProfile`): key, effective bands after overrides, target directions, plus the overrides
  themselves. The browser's job object stores the catalog profile and the raw preferences
  (`browser.ts:143`), which `browser_entry.py:32–37` and `results_view.py:31–35` re-resolve against the
  current overrides at presentation; a key alone cannot reproduce a report.

Where it is written: by the services layer, never the engine. `run_analysis_pipeline` gains a
`provenance` input (hashes, runtime, profile overrides) and writes the block into the report it builds at
`pipeline.py:284–296`, so the server and the worker stamp through one function. The CLI entry that ADR
0002 creates (`native_inference.analyze_file`) builds the same block with the same helper,
`pipeline.provenance_block(...)`, for its `--json` output and prints it under `--provenance`. Engine
results returned to the harness carry no block: a benchmark run records its provenance in the baseline's
own files (`docs/validation.md`, "Baseline provenance") and `compare.py` reads no provenance. The engine
dataclasses do not change, which keeps `engine → pipeline` out of the graph (ADR 0002 forbids it).

Browser storage: `StoredJob.provenance` stays, since the worker builds its task from it
(`browser.ts:104–109`); it is the analysis input. `StoredSession.provenance` stops being written; an
IndexedDB upgrade to version 5 (the cursor pattern at `storage/database.ts:19–61`) copies each old
session's object into `session.result.provenance` with `input_sha256` and `stored_sha256` null, because
the stored audio is post-conversion and `crypto.subtle` cannot run inside a `versionchange` transaction.
The `.vab` row keeps its `provenance` field so archives written before this change still import; the
importer copies it the same way (a reader for an old stored format stays as the import step). The
`AnalysisReport` schema gains the optional object (it has no `additionalProperties: false`).

The `jobs` row keeps `analysis_method_version` as JSON text of the map (no schema change). NULL still
reads as "1" for rows written before 2026-09-19. Every surface that shows a number reaches the block in
one lookup: `report.provenance` in the session payload, the stored report and the CLI's JSON.

## Alternatives considered

- Keep the two existing maps and add only `input_sha256`. Rejected: S2's one lookup becomes three
  (analysis map, headline map, row column) and the browser keeps a separate provenance object.
- A separate provenance sidecar file. Rejected: a second file per job doubles the atomicity surface
  (`job-lifecycle.md` already handles two files and an optional third).
- Hash the decoded, resampled samples instead of the upload. Rejected: `engine/audio.py:259` resamples
  in memory and the result would depend on the resampler version; the upload bytes are what the user
  gave the app and can be re-hashed from the stored file in the installed app.
- A `provenance` field on `AnalysisResult` stamped by a `pipeline` helper called from `analyze_file`
  (the round-1 version). Rejected in round 2: `engine.analyzer → pipeline` is an upward import and a
  cycle (`pipeline.py:18` imports the analyzer), `analyze_file` has no runtime or profile to pass, and
  the CLI's `analyze_sound` path and the harness's three entries would have stayed unstamped.
- Hash in `web/uploads.py` and in `enqueue` (the round-1 hashing points). Rejected in round 2: live
  takes, held submits and reruns never pass through `uploads.py`, and `enqueue` receives the trimmed
  WAV on the over-length path and the converted WAV on a rerun.

## Scenario scoring

| S1 | S2 | S3 | S4 | S5 | S6 | S7 | S8 | S9 | S10 | S11 | S12 | S13 | S14 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| + | + | 0 | + | + | 0 | 0 | + | 0 | 0 | 0 | 0 | + | 0 |

## Sensitivity and tradeoff points

Sensitivity: S2 depends on `runtime.revision`; the three-source rule above gives every install a value
or an explicit `none`. Tradeoff: result documents grow by about 1 KB; the map is already most of that. The
IndexedDB upgrade to 5 is a one-time copy per session row. Old browser sessions keep a null
`input_sha256` for good.

## Risks and non-risks

Risk: hashing a 2 GiB upload on the browser UI thread. Mitigation: `storage/blobs.ts:88` already hashes
blobs for the backup; the installed app hashes the file on disk in the job-creation path.
Risk: a conversion-format divergence between runtimes (the browser decodes FLAC/M4A, the installed app
passes them to the engine). `input_sha256` is the same in both because it is taken before conversion;
the fixture test below uses a FLAC file for that reason, and `stored_sha256` names the converted blob.
Risk: the editable install's `git rev-parse` adds a subprocess at startup. Accepted: once per process,
and `scripts/verify_benchmark.py:109` already does the same for its own provenance.
Non-risk: compatibility of old installed rows; they resolve as today and are not rewritten.

## Assumptions

`AnalysisProvenance` in `storage/types.ts` stays as the job's input record; the report schema accepts an
added optional object; the `compare.py` keys stay.

## Falsifiable prediction

A test per runtime analyses `cmu-slt-a0001.wav` and a FLAC encoding of it that the test harness
produces from the committed WAV (`scripts/encode_flac_fixture.py`) and asserts: the block has the six fields;
`method_versions` has an entry for every key in `engine/method_versions.py` and the ceiling-search values
match the settings used; `input_sha256` equals the sha256 the test computes itself with `hashlib` /
`crypto.subtle` from the fixture bytes (never via the code under test); the two runtimes produce equal
`method_versions` and `input_sha256` for both files, and the browser's `stored_sha256` is non-null for
the FLAC file only. The browser half runs in the browser e2e suite, because the decode uses
`OfflineAudioContext`. Further cases: an installed rerun and a browser rerun keep the original
`input_sha256`; a trimmed over-length browser upload reports the original file's `input_sha256`; a
test-installed editable checkout reports `revision_source: git` and the current HEAD; the v5 migration
of a fixture database leaves every old session with the copied fields and a null hash. The parity gate's
`settings_equal` and `method_versions_equal` stay true for all 24 cases. If the browser and installed
hashes differ for the FLAC file, the hashing point is wrong in one of them.

## Revisit trigger

A metric whose method version depends on a model file (speaker similarity already does: model name and
version live in `speaker-embedding.json`); then the block gains `models[]`, which the browser type
already reserves.

## Evidence

`2026-10-23-architecture-design/data-model.md` §3.3; `models/results.py:1310, 1521`; `summaries/presentation.py:68–95`;
`engine/analyzer.py:910–935`; `pipeline.py:284–296`; `web/app/storage/types.ts:7–19, 70–80`;
`web/app/application/browser.ts:104–109, 142–143, 236`; `web/app/storage/store.ts:226–227`;
`web/app/application/audio-length.ts:48`; `web/uploads.py:60–72`; `web/realtime_api.py:488`;
`web/jobs_api.py:426`; `web/sessions_api.py:506`; `web/analysis_runtime.py:622, 638`;
`scripts/hatch_build.py:25–35`; `scripts/install_service.sh:62, 130`; `web/browser-runtime/build.py:496–497`;
`engine/audio.py:255–262`; `spikes/praat_browser/compare.py:100–101`; `2026-10-23-architecture-design/crosscheck/README.md` A1, A3,
U-X7, U-C3 and round 2 findings R2-3, R2-5, R2-7, R2-8, R2-9.
