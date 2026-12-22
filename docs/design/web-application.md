# Web application

The installed app's FastAPI server and the TypeScript UI that both versions share. The overview is [ARCHITECTURE.md](../ARCHITECTURE.md).

`web/app.py:create_app` registers the validation handler and routers before mounting
the static UI, so the user guide handles `/docs` and `/docs/`.
Swagger UI: `/api/docs`; ReDoc: `/api/redoc`; schema: `/api/openapi.json`.

| Router | Prefix | Role |
|--------|--------|------|
| `web/api.py:router` | `/api/v1` | Config, preferences, exercises, profiles, `evidence-status`, `docs-links`, `health` |
| `web/jobs_api.py:jobs_router` | `/api/v1` | Upload, status, SSE progress, audio, held jobs; worker in `web/analysis_runtime.py` |
| `web/practice_api.py:practice_router` | `/api/v1` | Practice records |
| `web/sessions_api.py:sessions_router` | `/api/v1` | Saved sessions: list, detail, audio, rerun, delete |
| `web/references_api.py:references_router` | `/api/v1` | Speaker references |
| `web/transcript_api.py:transcript_router` | `/api/v1` | Edit saved-session transcript words |
| `web/backup_api.py:backup_router` | `/api/v1` | Backup export, restore and undo |
| `web/benchmark_api.py:benchmark_router` | `/api/v1/benchmarks` | Read-only benchmark dashboard data; guards run ids against path traversal |
| `web/realtime_api.py:realtime_router` | `/api/v1` | Live-preview WebSocket ([architecture §5](../ARCHITECTURE.md#5-api-storage-and-realtime-boundaries)) |
| `web/docs_router.py:docs_router` | none | Pre-rendered user guide from `src/vocal_analyzer/web/docs/en` |

`RevalidatingStaticFiles` serves `/`: hashed assets immutable for a year, other files `no-cache`.
Each analysis gives the browser one report: the `AnalysisResult`, the timeline, the
transcript when there is one, and the presentation and provenance fields built from them.

**Stores.** Scalar settings (`goal_profile`, `show_classification`, Whisper) live in
`config.toml`. Structured preferences live in `preferences.json` behind GET/PATCH
`/api/v1/preferences`. They include `target_overrides`, per-surface `layout`, `display`
and `reference_recordings`. The last maps goal profile keys to saved recording IDs.
Patching a key replaces that goal's reference. Setting it to `null` clears the link.
Re-analysis moves every link to the replacement session. Deleting a recording clears
its links. Restore and undo keep links only to recordings available afterward.

`web/ui_catalog.py` validates layouts and feeds `catalog.json`.
`web/practice_records.py` stores practice records
and the tombstones of deleted ones, in `practice.db`. `web/docs_registry.py` maps metric keys to
user-guide sections; tests check that every metric All measurements shows has one.

**Request security.** `web/security.py` refuses cross-origin HTTP mutations and, when
`VOCAL_WEB_SECRET` is set, mutations without it ([api/README.md](../api/README.md#access-key)).
The WebSocket accepts the connection, then closes it with 1008 before allocating anything
when the Origin or the key check fails; the server never echoes the credential subprotocol,
and origin checks alone are not authentication.
Audio routes enforce managed-root containment, fixed MIME types, `nosniff` and a sandbox CSP.

**UI.** Vite bundles strict TypeScript in `web/app/` and CSS in `web/ui-src/` from
`src/vocal_analyzer/web/static/index.html` into `src/vocal_analyzer/web/build/`. Four
hash routes (`#practice`, `#recordings`, `#progress`, `#settings`) plus a developer
benchmark view. `*-logic.ts` and `*-math.ts` hold pure logic tested without a DOM;
rendering uses `createElement` and `textContent`, never raw-HTML setters.

The UI calls one `ApplicationOperations` interface (`web/app/application/`), chosen at build
time by `VITE_APPLICATION_MODE`:

- `http` (default): the FastAPI routers above.
- `browser`: analysis in a Web Worker (`web/app/worker/`) on the bundled Rust
  `vocal-core` WebAssembly module (`web/app/wasm/`); sessions, recordings, journal
  checkpoints and preferences in IndexedDB and OPFS (`web/app/storage/`); a service
  worker serves the app shell offline (`web/app/packages/`). Speaker similarity in
  `web/app/inference/` is wired through `web/app/application/browser-bootstrap.ts` and
  the acoustic worker. The release publishes the pinned speaker model package and the
  user installs it under Settings; until then the browser reports `model_not_installed`.
  Transcription there is unconnected; the browser reports no transcription backend.
  Releases are assembled by `web/deploy/` ([the Pages release
  guide](../deploy/browser-pages-release.md)).
