# vocal-analyzer — system architecture

This document describes the boundaries, data flow, persistence and invariants of the
code base, for anyone changing it. Setup and verification are in
[CONTRIBUTING.md](../CONTRIBUTING.md); the benchmark harness is in
[BENCHMARKS.md](../BENCHMARKS.md). The diagrams show stable responsibilities; file names
are anchors for navigation, and a move that keeps responsibilities should not need a
diagram change.

## Contents

1. [Summary](#1-summary)
2. [Containers](#2-containers)
3. [Packages](#3-packages)
4. [Browser version](#4-browser-version)
5. [Analysis pipeline](#5-analysis-pipeline)
6. [Data model](#6-data-model)
7. [API contract guarantees](#7-api-contract-guarantees)
8. [Web application](#8-web-application)
9. [Realtime live preview](#9-realtime-live-preview)
10. [Operational attributes](#10-operational-attributes)
11. [Critical invariants](#11-critical-invariants)
12. [Change impact](#12-change-impact)

---

## 1. Summary

`vocal-analyzer` analyses a voice recording with Parselmouth (Praat), maps the
measurements onto research-derived reference bands and the user's own targets, and
renders the result in a web UI (Home, Studio, Practice, Settings) and a CLI. The same
Python engine runs in two places: in a local FastAPI server (the installed app, also used
by the CLI) and, compiled with Pyodide, in a Web Worker in the browser (the browser
version, a static site). Either way, recordings and results stay on the user's device.

The repository has three parts: `src/vocal_analyzer/` (the Python product), `web/` (the
TypeScript UI, browser worker, storage and release tooling) and `benchmarks/` (a
local-first regression harness that runs the product as a library against normalised
corpora).

```mermaid
flowchart LR
    User[User] --> CLI[vocal-analyzer CLI]
    User --> UI[TypeScript UI]
    UI <-->|installed app: HTTP, SSE, WebSocket| Web[FastAPI server]
    UI <-->|browser version: messages| Worker[Pyodide Web Worker]
    CLI --> Engine[Python analysis engine]
    Web --> Engine
    Worker --> Engine
    Web --> Realtime[Realtime live-preview engine]
    Worker --> Realtime
    Realtime -->|Stop: WAV becomes a normal job| Engine
    Engine --> Praat[Parselmouth / Praat]
    Engine --> Result[AnalysisResult]
    Result --> Registry[Metric display registry and summary]
    Result --> Storage[(JobStore or browser store)]
    Bench[benchmarks/] --> Engine
```

In the installed app the browser talks only to the local FastAPI server over same-origin
HTTP, Server-Sent Events (job progress) and a WebSocket (live preview). In the browser
version the static site serves code and the runtime package; analysis, storage and
optional speaker inference run on the device. Whisper models and the WeSpeaker ONNX
model are optional, user-installed and loaded on demand.

Questions to ask of any change:

1. Does it keep `analyze_sound()` as the computation boundary?
2. Does it keep whole-recording formants as the continuity baseline?
3. Does it change the serialized `AnalysisResult`, the `JobStore` shape or a measurement
   method version (`docs/design/measurement-methods.md`)?
4. Does it need new reference-band, summary or user-guide text?
5. Will it move benchmark baselines, tolerances or normalisation?
6. Does it behave the same in the installed app and the browser version?

| Aspect | Choice |
|--------|--------|
| **Product shape** | Single-user. Installed app: CLI plus a local FastAPI server. Browser version: the same UI as a static site with the engine in a Web Worker. No hosted multi-user service |
| **Core computation** | Python orchestration around Parselmouth for F0, formants, HNR, intensity and spectral measures; NumPy-only sibilant heuristics; optional ONNX speaker embedding and Whisper transcription |
| **Domain logic** | Reference bands (`models/ranges.py`), goal profiles (`models/profiles.py`), the metric display registry (`summaries/metric_registry.py`) and plain-English summaries (`summaries/interpreter.py`). Acoustic cues are correlates of perception, not determinants |
| **Persistence** | Installed: SQLite job index plus JSON and audio sidecars under the OS user data directory, `config.toml` and `preferences.json`. Browser: IndexedDB and OPFS |
| **Regression** | `benchmarks/`, local-first; its modules and committed public baselines ship in the wheel for the benchmark dashboard |

Non-goals: multi-tenant storage, cloud sync, a hosted streaming service and clinical
certification.

---

## 2. Containers

The CLI, the FastAPI app and the browser worker are entrypoints over one shared library
core (`engine`, `pipeline`, `realtime`, `models`, `summaries`). None of them owns analysis
semantics, so a recording produces the same `AnalysisResult` on every path.

```mermaid
flowchart TB
    subgraph cli [CLI entrypoint]
        Typer[Typer CLI]
        Display[Rich / JSON / Markdown / HTML renderers]
    end

    subgraph web [FastAPI app]
        REST[REST routers /api/v1]
        Bench[Benchmark router /api/v1/benchmarks]
        RT[Realtime WebSocket /api/v1/realtime/ws]
        DocsR[User-guide router /docs]
        Static[Vite-built TypeScript UI]
        Prefs[(config.toml + preferences.json)]
    end

    subgraph core [Shared library core]
        Pipeline[pipeline.run_analysis_pipeline]
        Engine[Analysis engine + engine/neural]
        Realtime[Realtime streaming engine]
        Summaries[metric_registry + interpreter]
        Models[Models, ranges, profiles]
        Storage[JobStore: SQLite + sidecars]
    end

    Typer --> Engine
    Typer --> Summaries
    Typer --> Display
    Typer --> Storage
    Static <--> REST
    Static <--> RT
    REST --> Pipeline
    REST --> Storage
    REST --> Prefs
    RT --> Realtime
    RT --> Storage
    Pipeline --> Engine
    Pipeline --> Summaries
    Bench --> BenchArt[(benchmarks/.artifacts + baselines)]
    DocsR --> UserDocs[(web/docs/en)]
    Engine --> Models
    Realtime --> Models
    Summaries --> Models
    Storage --> Models
    Engine --> PM[[Parselmouth]]
```

A stopped live session does not persist its preview packets: it writes a WAV and submits
a normal analysis job, so history, comparison and benchmarks stay anchored on the batch
`AnalysisResult`. The benchmark router is read-only and never drives analysis.

---

## 3. Packages

| Path | Role |
|------|------|
| `vocal_analyzer.cli` | Typer app and commands (`analyze`, `history`, `compare`, `config`, `transcribe`, `serve`, `doctor`, `warm-whisper`, `enroll-reference`, `list-references`, `migrate`); Rich, JSON, Markdown and HTML output |
| `vocal_analyzer.engine` | Audio I/O, pitch, formants (whole-recording and per-vowel), voice quality, CPPS, LTAS, jitter and shimmer, HNR, intensity, F0–tilt coherence, sibilant moments, optional transcription and alignment. `analyzer.analyze_sound` / `analyze_file` are the main API |
| `vocal_analyzer.engine.neural` | Optional ONNX infrastructure (model manifest, cache, session) and the WeSpeaker embedding and cosine similarity. Importing it never imports `onnxruntime`; `is_available()` defers that to call time. Model files are never bundled; they live under `platformdirs.user_cache_dir`, overridable with `VOCAL_ANALYZER_MODEL_CACHE` |
| `vocal_analyzer.pipeline` | `run_analysis_pipeline`: one complete report (analysis, timeline, alignment, metric presentation, charts) from explicit adapter inputs, shared by the server and the browser worker |
| `vocal_analyzer.realtime` | Live-preview packets and the streaming engine; `realtime/browser.py` is the browser worker's session |
| `vocal_analyzer.models` | Frozen dataclasses: `AnalysisResult` and its parts, `ranges`, `profiles`, timeline and transcription payloads |
| `vocal_analyzer.summaries` | `metric_registry.build_metric_displays`, the one profile-aware display contract every surface renders; each family has one canonical default field (`docs/design/presentation-policy.md`). `interpreter.generate_summary` writes the plain-English summary |
| `vocal_analyzer.exercises` | Guided practice exercises: definitions, an adaptive library seeded from the user's history, target profiles, scoring |
| `vocal_analyzer.perception` | The PVQD CAPE-V voice-quality model. Runtime prediction uses committed JSON coefficients and NumPy; the `[perception]` extra is for training only |
| `vocal_analyzer.visualizations` | Vowel-space SVG builders for the HTML report and the web UI |
| `vocal_analyzer.storage` | `JobStore` (SQLite index plus `jobs/<id>/job.json`, `result.json`, audio); `enrollments` for speaker references; `paths` honours `VOCAL_ANALYZER_DATA_DIR` and `VOCAL_ANALYZER_CONFIG_DIR` |
| `vocal_analyzer.web` | FastAPI app factory, routers, DTOs, error envelope, SSE job events, preferences, UI catalog and practice-record stores, the user-guide router and the static mount |
| `web/app/` | The TypeScript UI, the `ApplicationOperations` interface and its two implementations, the browser worker, storage and package installer (§8) |
| `web/browser-runtime/`, `web/deploy/` | The pinned Pyodide/Parselmouth WASM build and the Pages release assembly |

`benchmarks/` is a sibling of `src/`: it imports `vocal_analyzer` and adds corpus
download, normalisation, runs, comparisons and baselines. Generated caches, run
artifacts, private-local data, perf fixtures and audio stay out of the wheel.

Optional extras: `web` (FastAPI, uvicorn, websockets, multipart), `transcribe`
(faster-whisper; mlx-whisper on macOS arm64), `neural` (onnxruntime), `perception`
(training only) and `validation-comparators` (offline benchmark comparators).
`make sync` installs `web`, `transcribe` and `neural` together.

---

## 4. Browser version

Decided in September 2026 (epic #569) and live as an unlisted preview since 2026-09-23.

- **Run the Python engine in the browser, not a rewrite.** Pyodide runs the existing
  `vocal_analyzer` package in a Web Worker, with an owned, reproducible WebAssembly build
  of Parselmouth 0.4.7 / Praat 6.1.38 (`web/browser-runtime/`). One engine means one set
  of analysis semantics; release gates compare browser and native outputs on fixtures.
- **Static hosting only.** Cloudflare Pages serves the app, the runtime package and the
  user guide. There is no analysis backend, account or sync. Pages caps each file at
  25 MiB; release assembly enforces that and splits the source archive into parts.
- **Data stays on the device.** Sessions and preferences live in IndexedDB, recordings and
  large blobs in OPFS. Storage is tied to the origin; users move or back up data by export
  and import.
- **Offline after one install.** The runtime is a hash-verified package installed with
  the user's consent and served offline by a service worker. The service worker does not
  run analysis, because browsers may terminate it.
- **One acoustic worker.** Live preview takes priority; batch analysis waits until capture
  stops. A second Pyodide instance would duplicate interpreter memory.
- **Limits accepted:** device RAM and storage bound recording length; closing the tab can
  interrupt work; the shipped code and models are public; native-only features
  (transcription, forced alignment, the CLI) stay in the installed app.

---

## 5. Analysis pipeline

Analysis has two phases: `prepare_analysis_workspace` builds the reusable Praat state,
then `analyze_workspace` runs the extractors in order.

```mermaid
sequenceDiagram
    participant C as analyze_cmd / pipeline
    participant AF as analyze_file
    participant A as analyze_sound
    participant PW as prepare_analysis_workspace
    participant AW as analyze_workspace

    C->>AF: Path, AnalysisConfig
    AF->>A: load_audio → Sound, config
    A->>PW: validate + clipping + pitch frame track + SNR + prepare formants
    PW-->>A: AnalysisWorkspace (Parselmouth objects stay here)
    A->>AW: workspace, config
    Note over AW: formants → voice quality (+ CPPS, LTAS, jitter/shimmer)<br/>→ sibilants → speaker similarity → HNR → intensity<br/>→ warnings → F0–tilt coherence → metric_evidence<br/>→ optional PVQD CAPE-V perception
    AW-->>A: AnalysisResult
    A-->>C: AnalysisResult
```

Most extractors are best-effort: speaker similarity, PVQD perception and the optional
voice-quality complements become `None`, with a reason code in `metric_evidence`, rather
than failing the analysis.

**Formant modes.** `whole` keeps voiced-frame medians (the continuity baseline for history
and benchmarks). `per_vowel` adds vowel nuclei, stability weighting and aggregates. `both`
runs both, and `FormantResult`'s flat `f1_median`–`f3_median` come from the whole-recording
analysis when it is present.

**Workspace reuse.** The `AnalysisWorkspace` holds the original and preprocessed sound,
audio info, clipping fraction, pitch track, voiced frames, pitch bounds, the selected
formant ceiling and the Burg formant object. Timeline extraction and transcript-segment
formants read it instead of rerunning Praat. `AnalysisResult` stays serialisation-safe:
Parselmouth objects never leave the workspace.

**Transcription backends.** `engine/transcription.py:resolve_whisper_backend` maps `auto`,
`faster-whisper` or `mlx` to an implementation; `auto` prefers MLX on macOS arm64 when
`mlx-whisper` is installed. The faster-whisper path caches the most recently used model in
process.

---

## 6. Data model

```mermaid
erDiagram
    Job ||--o| AnalysisResult : result
    AnalysisResult ||--|| AudioInfo : has
    AnalysisResult ||--|| PitchResult : has
    AnalysisResult ||--|| FormantResult : has
    AnalysisResult ||--|| HarmonicityResult : has
    AnalysisResult ||--|| IntensityResult : has
    AnalysisResult o|o| VoiceQualityResult : optional
    AnalysisResult o|o| SibilantResult : optional
    AnalysisResult o|o| VoiceQualityPerceptionResult : optional
    AnalysisResult o|o| SpeakerSimilarityResult : optional
    AnalysisResult o|o| F0TiltCoherence : optional
    AnalysisResult ||--o{ MetricEvidence : "metric_evidence map"
    FormantResult o|o| WholeRecordingFormantAnalysis : optional
    FormantResult o|o| PerVowelFormantAnalysis : optional
    PerVowelFormantAnalysis ||--|{ VowelSegment : contains
    PerVowelFormantAnalysis ||--|{ VowelClassSummary : contains
```

`audio_info`, `pitch`, `formants`, `harmonicity` and `intensity` are always present
(`intensity.mean_db` can be `None`); the other parts are `None` when their extractor was
off, not applicable or failed. `metric_evidence` maps each metric key to a confidence and
reason codes that every renderer reads. `AnalysisResult.to_dict()` gives the JSON payload;
`FormantResult.from_dict` still reads legacy flat formant keys.

---

## 7. API contract guarantees

These apply to every `/api/*` route. The route reference is [api/README.md](api/README.md)
and the committed `api/openapi.json`.

**Stored-blob schema version.** Every `jobs/<id>/job.json` and `result.json` carries
`schema_version` (currently `"2"`). Any other value raises
`UnsupportedSchemaVersionError`, returned as `CODE_SCHEMA_UNSUPPORTED` with
`details.found` and `details.expected`. Legacy `history.json` and
`sessions/<id>/web_result.json` are read only by `vocal-analyzer migrate`.

**Measurement versions and attempts.** `analysis_method_version` versions metric
definitions separately from the blob schema
([measurement-methods.md](design/measurement-methods.md)); history, comparison and
benchmarks refuse unqualified deltas across a method change. Each job submission reserves
an attempt number that workers must match when they write progress, results, terminal
state or embeddings. Writes take SQLite's `BEGIN IMMEDIATE` reservation and land through
`atomic_write_text`. See [the job lifecycle](design/job-lifecycle.md).

**Error envelope.** Errors under `/api/` go through `web/errors.py:api_error_response`:

```json
{"code": "validation_failed", "message": "pitch_floor: Input should be greater than or equal to 40",
 "error": "pitch_floor: Input should be greater than or equal to 40", "details": {"errors": []}}
```

`code` is a stable slug from the `CODE_*` constants; `error` repeats `message` for clients
that read `data.error`; `details` is optional. FastAPI validation errors, HTTP exceptions
(unknown routes, wrong methods) and unhandled exceptions use the same envelope; unhandled
errors return a generic message and are logged. `format_pydantic_message` and
`scrub_pydantic_errors` are shared by both validation paths. The user guide and static
files are outside this contract.

**Settings DTO.** `web/dto/analysis_settings.py:AnalysisSettings` (frozen) is the one
contract for per-analysis settings, consumed by `POST /api/v1/jobs` and
`POST /api/v1/sessions/{id}/jobs`. Field rules live there, not in route handlers.

---

## 8. Web application

`web/app.py:create_app` registers the validation handler, includes the routers below and
mounts the static UI last, so the user-guide router serves `/docs` and `/docs/` first.
Swagger UI is at `/api/docs`, ReDoc at `/api/redoc`, the schema at `/api/openapi.json`.

| Router | Prefix | Role |
|--------|--------|------|
| `web/api.py:router` | `/api/v1` | Config, preferences, practice records, exercises, profiles, `ui/catalog`, `evidence-status`, `docs-links`, `health` |
| `web/jobs_api.py:jobs_router` | `/api/v1` | Upload, status, SSE progress, audio, held jobs; worker plumbing in `web/analysis_runtime.py` |
| `web/sessions_api.py:sessions_router` | `/api/v1` | Saved sessions: list, detail, audio, rerun, delete |
| `web/references_api.py:references_router` | `/api/v1` | Speaker references |
| `web/synthesis_api.py:synthesis_router` | `/api/v1` | A synthesised voice sketch from a saved take or from the current targets |
| `web/benchmark_api.py:benchmark_router` | `/api/v1/benchmarks` | Read-only benchmark dashboard data; guards run ids against path traversal |
| `web/realtime_api.py:realtime_router` | `/api/v1` | The live-preview WebSocket (§9) |
| `web/docs_router.py:docs_router` | none | The pre-rendered user guide from `src/vocal_analyzer/web/docs/en` |

Static assets are served by `RevalidatingStaticFiles` at `/` with no-cache revalidation.
The browser receives three payloads per analysis: the `AnalysisResult`, the timeline and
the transcript.

**Stores.** `config.toml` holds scalar settings (`goal_profile`, `show_classification`,
Whisper); `preferences.json` holds structured preferences (`target_overrides`, per-surface
`layout`, `display`) behind GET/PATCH `/api/v1/preferences`. `web/ui_catalog.py` validates
layouts against GET `/api/v1/ui/catalog`. `web/practice_records.py` is a capped practice
store. `web/docs_registry.py` maps each metric key to a user-guide page; a test fails if a
metric has no entry.

**Request security.** When `VOCAL_WEB_SECRET` is set, HTTP mutations and the WebSocket
handshake require the key, which the browser sends in a WebSocket subprotocol that the
server does not echo. Origin checks alone are not authentication. Audio routes enforce
managed-root containment, fixed MIME types, `nosniff` and a sandbox CSP. See
[the realtime API](api/realtime.md).

**UI.** Strict TypeScript in `web/app/`, built by Vite from
`src/vocal_analyzer/web/static/index.html` into `src/vocal_analyzer/web/build/`. Four
hash routes (`#home`, `#analyze` for Studio, `#practice`, `#settings`) plus a developer
benchmark view. Pure logic lives in `*-logic.ts` and `*-math.ts` modules tested without a
DOM; rendering uses `createElement` and `textContent`, never raw-HTML setters. Styling is
Tailwind v4 compiled to the committed `web/static/dist/app.css`.

The UI calls one `ApplicationOperations` interface (`web/app/application/`), chosen at build
time by `VITE_APPLICATION_MODE`:

- `http` (default): the FastAPI routers above.
- `browser`: analysis in a Web Worker (`web/app/worker/`) on Pyodide with the pinned
  Parselmouth build; sessions, recordings and preferences in IndexedDB and OPFS
  (`web/app/storage/`); the runtime as a hash-verified package served offline by a service
  worker (`web/app/packages/`). Speaker-embedding and transcription code in
  `web/app/inference/` is not yet connected to the surfaces. Releases are assembled by
  `web/deploy/` ([the Pages release guide](deploy/browser-pages-release.md)).

---

## 9. Realtime live preview

`vocal_analyzer.realtime` is a streaming engine with no batch or network dependencies.
`realtime/analyzer.py:StreamingAnalyzer` takes PCM frames and, on a fixed hop, emits
frozen `RealtimePacket`s (schema `realtime-packet-v2`) from `levels`, `pitch`,
`rolling_stats` and the experimental `sibilants`, `quality` and `resonance` modules.
`ring_buffer.py` schedules frames; `recorder.py:PcmRecorder` writes the take to a WAV.

| Tier | Contents |
|------|----------|
| Live frame (about 20 ms hop) | Level, peak, clipping, voicing, preview F0 |
| Rolling (trailing window) | F0 statistics and experimental sibilant, quality and resonance estimates, each with confidence and reasons |
| Final (batch job after Stop) | The canonical `AnalysisResult` |

When the F0 continuity prior overrides a frame's strongest period, the frame carries
`pitch_ambiguous`. A bounded odd-harmonic check detects a lasting lower-octave conflict,
which clears when the reading stops being octave-related to the disputed candidate and
never outlasts 1 s. Ambiguous frames are left out of pitch distributions, rolling
confidence and scoring, but still count towards `% voiced`.

Installed app: `web/realtime_api.py` serves the WebSocket and `web/realtime_sessions.py`
runs each `RealtimeSession` on a worker thread behind bounded queues that drop and count
under backpressure; `RealtimeSessionManager` caps active sessions (default 2), and a
session ends after 30 s idle or 10 min. On **Stop** the server submits a normal job and
returns its `job_id`; **Discard** removes the take. See
[realtime-feedback.md](design/realtime-feedback.md) and [api/realtime.md](api/realtime.md).

---

## 10. Operational attributes

| Concern | Notes |
|---------|--------|
| **Portability** | CLI and local server anywhere Python runs; SQLite is embedded. The browser version needs a browser with WebAssembly, workers, IndexedDB and OPFS |
| **Privacy** | All data stays local: the OS user data directory, a Docker volume or the browser's storage |
| **Testability** | `analyze_sound` does no file I/O; engine tests use `Sound` objects |
| **Performance** | No interactive SLA; `benchmarks/perf/` tracks timing and memory |
| **Extensibility** | A new metric touches `engine/`, `models/results.py`, `ranges`, `summaries/metric_registry.py`, `interpreter`, `web/docs_registry.py` and benchmarks; follow `.claude/skills/metric-change/SKILL.md` |

---

## 11. Critical invariants

| Invariant | Why it matters |
|-----------|----------------|
| `analyze_sound()` is the computation boundary; `analyze_file()` only loads files | The engine stays testable without I/O, and every entrypoint shares one analysis |
| Whole-recording formants are the baseline; per-vowel formants are additive | History, flat payload fields and benchmarks stay comparable |
| Benchmark comparisons drop raw `vowel_segments` and `vowel_summaries` | Stability checks look at aggregates, not noisy segment detail |
| CLI, server and browser worker share one engine and produce the same `AnalysisResult` | Results never fork by entrypoint |
| Realtime preview packets are never persisted as `AnalysisResult` | Live values are transient; a stopped take goes through the normal job path |
| `build_metric_displays` is the one metric-display contract | Label, family, category and profile behaviour change in one place |
| Scalars in `config.toml`, structured preferences in `preferences.json` | CLI defaults and web layout state stay separate; layouts are catalog-validated |
| Product data is local only | No account, sync or hosted storage |
| `benchmarks/` ships only modules and committed public baselines in the wheel | The dashboard works after install; private and audio payloads stay out |

---

## 12. Change impact

| If you change... | Expect to touch... | Coupling to remember |
|------------------|--------------------|----------------------|
| Pitch extraction | `engine/pitch.py`, `models/results.py`, `models/ranges.py`, `summaries/interpreter.py` | Formants depend on `VoicedFrameInfo` from pitch extraction |
| Formant method | `engine/formants.py`, `engine/vowel_segments.py`, `models/results.py`, benchmarks | Whole-recording stays the baseline; bump the method version |
| Metric interpretation | `models/ranges.py`, `summaries/interpreter.py`, `cli/display.py` | Benchmarks classify with the same ranges |
| Session or history behaviour | `storage/jobs.py`, `cli/history_cmd.py`, web API tests, `web/app/storage/` | CLI history, compare and the web UI read the same jobs |
| Metric display | `summaries/metric_registry.py`, `web/docs_registry.py`, surface tests | One registry feeds every surface; a new metric needs a guide entry |
| Web API or DTO | `web/*_api.py`, `web/analysis_runtime.py`, `web/dto/*`, `web/errors.py`, `docs/api/openapi.json` (`make openapi`) | The OpenAPI artifact is checked in CI; the browser implementation of `ApplicationOperations` must match |
| Realtime preview | `realtime/*`, `web/realtime_*.py`, `web/app/worker/live-*.ts`, `docs/api/realtime.md` | Packets stay separate from `AnalysisResult` on both transports |
| Benchmark corpus or tolerances | `benchmarks/manifest_*.py`, `controls.py`, `tolerances.py`, baselines | Rebless in a dedicated, reviewable change ([BENCHMARKS.md](../BENCHMARKS.md)) |

Diagrams use [Mermaid](https://mermaid.js.org/), which GitHub renders.
