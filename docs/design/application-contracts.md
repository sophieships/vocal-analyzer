# Application operations and boundary contracts

`web/app/application/operations.ts` is the application transport boundary. Studio
imports the live `application` binding from `bootstrap.ts`. A host installs its
adapter with `installApplication(operations)` before screen initialization. The
HTTP adapter uses the existing shared authentication fetch wrapper and access-key
WebSocket subprotocol. DOM rendering, microphone capture, and scientific method
resolution retain their existing owners.

## Callers

Every surface (Home, Studio and its library, history and compare views, Practice,
Settings, and the shared preference, job-event and realtime modules) reaches the
server or the browser runtime only through `application` operations. The only
direct `fetch` calls in `web/app/` outside `application/` load runtime packages
and the offline shell. Job callbacks translate typed events; the realtime client
keeps microphone and stop/discard lifecycle control while the HTTP adapter owns
WebSocket messages and authentication.

A representative flow is Studio file upload → settings → job creation
→ validated progress → completed report → playback. Opening a saved recording,
exporting its JSON/audio and rerunning its analysis use the same operations.
The HTTP server exposes no active-job cancellation endpoint; capabilities report
`cancel: false`, and `cancelJob` rejects with `CAPABILITY_UNSUPPORTED`.

## Canonical sources and generation

`scripts/dump_application_contracts.py` exports JSON Schema from the Python
analysis dataclasses, timeline/alignment models, realtime models, preferences and
request DTOs. The narrow HTTP envelopes and worker/archive envelopes are declared
in that exporter. `AnalysisResult.voiced_times` is an in-process sidecar excluded
by the existing serializer. Optional historical fields stay optional; explicit
`null` remains distinct from numeric zero. Scientific numbers must be finite.
Python remains responsible for scientific interpretation and domain invariants.

`generate.mjs` derives TypeScript declarations and standalone Ajv validators from
that single schema. Validators are compiled and bundled during generation; the
browser uses no dynamic schema compilation. Regenerate after changing a source
model or wire envelope:

```sh
VOCAL_ANALYZER_DATA_DIR=/tmp/va-contract-data \
VOCAL_ANALYZER_CONFIG_DIR=/tmp/va-contract-config \
uv run python scripts/dump_application_contracts.py
npm run contracts:generate
make check-contracts
npm run contracts:test
uv run pytest -q tests/test_web/test_application_contracts.py tests/test_web/test_app_js.py
```

The Python contract test checks schema freshness and exercises the TypeScript
adapter using actual FastAPI responses from the existing mocked analysis pipeline.
`make check-contracts` (`generate.mjs --check`, also run in CI) fails when the
committed declarations or validators differ from what `schema.json` generates.
JSON-shaped metadata bags retain `unknown` values; scientific fields, event variants
and operations have explicit generated types. Unknown worker variants or versions fail before dispatch.

## Version and migration ownership

| Boundary | Version and owner |
| --- | --- |
| HTTP | `/api/v1`, owned by FastAPI DTOs and the schema exporter. Existing completed-job payloads retain analysis-time interpretation; session reads retain current-profile interpretation. |
| Scientific report | Existing `analysis.analysis_method_version` and the per-headline `method_versions` map resolved by the shared Python presentation pipeline; session listings carry the same map. |
| Preferences | Existing `schema_version` from `web/preferences.py`. Partial patch and explicit null reset behavior derives from `PreferencesPatch`. Revision/conflict semantics remain owned by #469 and must extend the canonical DTO before adapter migration. |
| Worker | Protocol `version: 1`, owned by `worker-protocol.ts` and the exporter. Every request/event includes `requestId`, `jobId`, and nonnegative `generation`; consumers call `isCurrentEvent` before applying messages. Changes require a version increment and coordinated producer/consumer rollout. |
| Native persisted jobs | Existing JobStore schema version `2`; migrations remain owned by Python storage. |
| Browser persisted records | Storage issue #575 owns its schema, transaction and migration implementation. Persisted envelopes must validate the scientific report and artifact references before use. |
| Portable archive | `format: vocal-analyzer-session`, `version: 1`, `SessionArchive` schema. Storage/import issue #575 owns migration and import implementation; unsupported versions reject before writes. Existing Studio JSON export retains the existing HTTP session representation. |

Artifact references carry identity, kind, optional media type and byte length.
Worker requests carry references instead of filesystem paths. Worker computation
is in `web/app/worker/`, IndexedDB/OPFS storage in `web/app/storage/`, and archive
export and import in `web/app/storage/interchange.ts`. Neither worker generation fencing nor archive validation grants permission
to overwrite another job or recording.
