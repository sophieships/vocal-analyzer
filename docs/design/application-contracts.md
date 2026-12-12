# Application operations and boundary contracts

`web/app/application/operations.ts` is the application transport boundary. Studio
imports the live `application` binding from `web/app/application/bootstrap.ts`. A host
installs its adapter with `installApplication(operations)` before screen
initialization. The HTTP adapter sends requests through `authorizedFetch`
(`web/app/shared/auth-fetch.ts`) and opens the realtime WebSocket with the access-key
subprotocol. The boundary carries data only: screen modules render the DOM, the
realtime client captures the microphone, and Python resolves method versions
([measurement-methods.md](measurement-methods.md)).

## Callers

Every surface (Home, Studio and its library, history and compare views, Practice,
Settings, and the shared preference, job-event and realtime modules) reaches the
server or the browser runtime only through `application` operations. The only
direct `fetch` calls in `web/app/` outside `application/` load runtime packages
and the offline shell. Job callbacks translate typed events; the realtime client
keeps microphone and stop/discard lifecycle control while the HTTP adapter owns
WebSocket messages and authentication.

A representative flow is Studio file upload → settings → job creation
→ validated progress → completed report → playback. Opening a saved recording
and rerunning its analysis use the same operations.
The HTTP server exposes no active-job cancellation endpoint; capabilities report
`cancel: false`, and `cancelJob` rejects with `CAPABILITY_UNSUPPORTED`.

`getCapabilities` reports each runtime's duration limits in seconds, `null` meaning
none: `analysisMaxSeconds` for an upload and `liveMaxSeconds` for a live take. The
browser reports 1800 for uploads (`ANALYSIS_MAX_SECONDS` in `application/audio-length.ts`,
also bounded by the backup archive artifact byte limit) and 300 for live takes
(`LIVE_MAX_SECONDS`). The installed app reports no
analysis limit and the realtime session's `DEFAULT_MAX_SESSION_DURATION_S` (600) as its
live limit, which `scripts/dump_browser_catalog.py` writes into `catalog.json`
(`installed_limits`) for the HTTP adapter. Uploads in both builds ask before cutting a
recording to the limit the refusal reports (`startAnalysisWithinCap`), and the live
capture (`realtime-client.ts`) ends a take at `liveMaxSeconds` with the same message in
both builds; each adapter also enforces its own limit. The user guide's comparison table
(`docs/user/en/index.md`) lists both limits per build.

## Canonical sources and generation

`scripts/dump_application_contracts.py` exports JSON Schema from the Python
analysis dataclasses, timeline/alignment models, realtime models, preferences and
request DTOs. The HTTP envelopes and the worker and archive envelopes are declared
in that exporter. `AnalysisResult.voiced_times` is an in-process field that the
serializer leaves out. Optional historical fields stay optional; explicit
`null` remains distinct from numeric zero. Scientific numbers must be finite.
Python remains responsible for scientific interpretation and domain invariants.

`web/app/application/generate.mjs` derives TypeScript declarations and standalone
Ajv validators from that schema (`web/app/application/schema.json`). Validators are
compiled and bundled during generation; the browser uses no dynamic schema
compilation. Regenerate after changing a source
model or wire envelope:

```sh
VOCAL_ANALYZER_DATA_DIR=/tmp/va-contract-data \
VOCAL_ANALYZER_CONFIG_DIR=/tmp/va-contract-config \
uv run python scripts/dump_application_contracts.py
uv run python scripts/generate_acoustics_ts.py
npm run contracts:generate
make check-contracts
npm run contracts:test
uv run pytest -q tests/test_web/test_application_contracts.py tests/test_web/test_app_js.py
```

The Python contract test checks that the committed schema matches the exporter and
runs the TypeScript adapter against real FastAPI responses produced with the test
suite's mocked analysis pipeline.
`make check-contracts` (also run in CI) fails when the committed declarations or
validators differ from what `schema.json` generates (`generate.mjs --check`), or when
`web/app/application/acoustics.generated.ts` differs from the constants in
`models/acoustics.py` (`scripts/generate_acoustics_ts.py --check`). TypeScript imports
those constants from that module and holds no copy of its own (ADR 0005).
JSON-shaped metadata bags retain `unknown` values; scientific fields, event variants
and operations have explicit generated types. Unknown worker variants or versions fail before dispatch.

## Version and migration ownership

| Boundary | Version and owner |
| --- | --- |
| HTTP | `/api/v1`, owned by FastAPI DTOs and the schema exporter. Existing completed-job payloads retain analysis-time interpretation. A session read presents the stored report under the current goal profile and band overrides, without re-analyzing it or writing to it; its `provenance.profile` snapshot stays as stored. The browser adapter's `getSession(id)` does the same through the bundled WebAssembly core. Either way the report carries `presented_profile`, the current profile's key and display name (ADR 0010). |
| Scientific report | `analysis.analysis_method_version` and the per-headline `method_versions` map resolved from the stored version stamp and the headline paths in the display registry; session listings carry the same map. |
| Preferences | `schema_version` from `web/preferences.py`. Partial patches and explicit-null resets follow `PreferencesPatch`. HTTP mode identifies a version with an `ETag`, a quoted SHA-256 of the canonical preferences JSON, and a `PATCH` carrying `If-Match` with an older tag returns `409 preferences_conflict`. Browser mode keeps `{revision, value}` in IndexedDB. Both adapters raise `ApplicationError` `PREFERENCES_CONFLICT`. `preferences.json` stays at schema version 2 with no revision field. |
| Worker | Message protocol `version: 2`, owned by `web/app/application/worker-protocol.ts` and the exporter. Every request/event includes `requestId`, `jobId`, and nonnegative `generation`; consumers call `isCurrentEvent` before applying messages. Changes require a version increment and coordinated producer/consumer rollout. |
| Native persisted jobs | JobStore schema version `2` (`storage/job_rows.py`); Python storage owns its migrations. |
| Browser persisted records | `web/app/storage/` owns its schema, transaction and migration implementation. Persisted envelopes must validate the scientific report and artifact references before use. |
| Backup | `.vab` file with manifest `format: vocal-analyzer-backup`, `version: 4` (versions 1 to 3 are still restored), written by `web/app/storage/interchange.ts` and read by `web/app/storage/archive-format.ts` in the browser, and written and read by `storage/backup_archive.py` in the installed app (`GET /api/v1/backup`, `POST /api/v1/backup/restore`); the format is in `web/app/storage/BACKUP.md`. Unsupported versions reject before writes. The `SessionArchive` schema (`format: vocal-analyzer-session`, `version: 1`) is the report and audio-reference descriptor that the backup extends; no code writes it as a file. |

Artifact references carry identity, kind, optional media type and byte length.
Worker requests carry references instead of filesystem paths. Worker computation
is in `web/app/worker/`, IndexedDB/OPFS storage in `web/app/storage/`, and archive
export and import in `web/app/storage/interchange.ts`. A worker event whose
`generation` is not the job's current one is dropped, and an archive that validates
still cannot overwrite another job or recording.
