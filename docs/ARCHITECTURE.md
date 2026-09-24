# vocal-analyzer — system architecture

This document is aimed at **software architects** onboarding to the codebase: boundaries, data flow, persistence, the local web dashboard and realtime live-preview subsystems, and the separate benchmark harness. It complements [README.md](../README.md) (user-facing) and [BENCHMARKS.md](../BENCHMARKS.md) (benchmark workflow).

Architect starter pack:

- Start with [ARCHITECTURE_QUICKSTART.md](ARCHITECTURE_QUICKSTART.md) for the 5-minute view.
- Use [architecture-map.html](architecture-map.html) for an interactive systems map.
- Use this document when you need the fuller component, data, and benchmark detail.
- The **user-facing** docs site under `docs/user/en/*.md` is served
  inline by the FastAPI app at `/docs/*`. The Markdown is rendered
  at build time via `scripts/build_docs.py` (wired to `make docs`).
  The drift seam between metrics and user docs is
  `src/vocal_analyzer/web/docs_registry.py`; the matching test
  (`tests/test_web/test_docs_registry.py`) fails CI if a new metric
  ships without a docs pointer.

Diagram design rule:

- These diagrams aim to capture **stable seams and invariants**, not every current file edge.
- File names are included only as anchors for readers, not as the primary architectural truth.
- If a future PR moves code without changing responsibilities or contracts, the diagrams should usually stay the same.

---

## 1. Executive summary

| Aspect | Choice |
|--------|--------|
| **Product shape** | Single-user CLI plus a local FastAPI dashboard (upload analysis, live-mic practice, history/comparison, and a developer benchmark view), and a static browser build of the same UI that runs the analysis on the visitor's device (§7b); no hosted multi-user service |
| **Core computation** | Python orchestration around **Parselmouth** (Praat) for F0, formants, HNR, intensity, and spectral measures, plus NumPy-only sibilant heuristics and optional ONNX (speaker embedding) / Whisper (transcription) tiers |
| **Domain logic** | Research-derived **reference bands** (`models/ranges.py`) + a **metric display registry** (`summaries/metric_registry.py`) + **plain-English interpretation** (`summaries/interpreter.py`). Bands act as overlays; acoustic cues are correlates of perception, not determinants. |
| **Persistence** | Local SQLite job index plus JSON/audio sidecars under the OS user data directory (`platformdirs`); structured web preferences in `preferences.json` |
| **Regression / QA** | **Local-first** `benchmarks/` package; installed with the wheel for dashboard imports while generated/private benchmark payloads stay excluded |

Non-goals today: multi-tenant storage, cloud sync, a hosted real-time streaming
service, or clinical certification. Both the CLI and the web dashboard run
in-process on the user's machine (or a Docker container they control). Local
realtime microphone feedback is a separate live-preview subsystem with its own
transient packet schema; saved reports continue to come from the batch
analyzer.

---

## Canonical Architecture Views

Treat the next sections as the **timeless architectural core** of the repo.
They describe stable boundaries, contracts, invariants, and subsystem roles.
If code moves in a future PR but the responsibilities stay the same, these
sections should usually remain valid with little or no editing.

## 2. System context (C4 Level 1)

```mermaid
flowchart LR
    User([User / self-tracker])
    Browser([Local browser])
    CLI[vocal-analyzer CLI]
    Web[Local FastAPI dashboard]
    FS[(Audio files WAV/MP3)]
    History[(jobs.db + jobs/ user data dir)]
    PraatLib[[Praat via Parselmouth]]
    OptModels[[Optional Whisper / ONNX models]]

    User --> CLI
    User --> Browser
    Browser <-->|HTTP + SSE + WebSocket| Web
    CLI --> FS
    Web --> FS
    CLI --> History
    Web --> History
    CLI --> PraatLib
    Web --> PraatLib
    CLI -. opt-in .-> OptModels
    Web -. opt-in .-> OptModels
```

**External runtime:** Praat is used through `praat-parselmouth`; the CLI and the
web process each load audio into a `parselmouth.Sound` and run Praat-backed
algorithms in-process. In the server build, the browser only ever talks to the
**local** FastAPI app over same-origin HTTP, Server-Sent Events (job progress),
and a WebSocket (live mic preview) — there is no remote service. Whisper
transcription models and the WeSpeaker ONNX embedding are optional,
user-provided, and loaded on demand.

---

## 3. Containers (C4 Level 2)

The product ships two entrypoints — the Typer CLI and the FastAPI web app — over
**one shared library core** (`engine`, `realtime`, `models`, `summaries`,
`storage`). Neither entrypoint owns analysis semantics; both call into the same
engine so a recording analyzed in the dashboard and one analyzed from the CLI
produce the same `AnalysisResult`.

```mermaid
flowchart TB
    subgraph cli [CLI entrypoint]
        Typer[Typer CLI layer]
        Display[Rich + JSON/Markdown/HTML renderers]
    end

    subgraph web [Web entrypoint: FastAPI app]
        REST[REST router /api/v1]
        Bench[Benchmark router /api/v1/benchmarks]
        RT[Realtime WebSocket /api/v1/realtime/ws]
        DocsR[User-docs router /docs]
        Static[Vite-built TypeScript UI]
        Prefs[(config.toml + preferences.json)]
    end

    subgraph core [Shared library core]
        Engine[Analysis engine + engine/neural]
        Realtime[Realtime streaming engine]
        Summaries[metric_registry + interpreter]
        Models[Domain models, ranges, profiles]
        Storage[JobStore: SQLite + JSON/audio sidecars]
    end

    Typer --> Engine
    Typer --> Summaries
    Typer --> Display
    Typer --> Storage
    Static <--> REST
    Static <--> RT
    REST --> Engine
    REST --> Summaries
    REST --> Storage
    REST --> Prefs
    RT --> Realtime
    RT --> Storage
    Bench --> BenchArt[(benchmarks/.artifacts + baselines)]
    DocsR --> UserDocs[(packaged web/docs)]
    Engine --> Models
    Realtime --> Models
    Summaries --> Models
    Storage --> Models
    Engine --> PM[[Parselmouth]]

    Audio[(Audio files)]
    Disk[(jobs.db + jobs/<id>/)]
    Engine --> Audio
    Storage --> Disk
```

A stopped realtime session does not persist preview packets: it writes a WAV and
submits a **normal** analysis job through the same engine + `JobStore` path, so
history, comparison, and benchmarks all stay anchored on the batch
`AnalysisResult`. The benchmark router is read-only and serves run artifacts and
baselines for the developer dashboard; it never drives analysis.

---

## 4. Package structure and responsibilities

| Path | Role |
|------|------|
| `vocal_analyzer.cli` | Typer app, commands (`analyze`, `history`, `compare`, `config`, `transcribe`, `serve`, `enroll-reference`, `list-references`, `migrate`), Rich/JSON/Markdown/HTML output |
| `vocal_analyzer.engine` | Audio I/O, pitch (F0), formants (whole + optional per-vowel), voice quality / CPPS / LTAS / perturbation, HNR (`extract_hnr`), intensity, F0–tilt coherence, heuristic sibilant moments, and optional transcription/alignment; **`analyzer.analyze_sound` / `analyze_file`** are the main API |
| `vocal_analyzer.engine.neural` | Opt-in tier-3 ONNX infrastructure (model cache/manifest/session) plus the WeSpeaker speaker-embedding + cosine-similarity path; never imports `onnxruntime` at package load |
| `vocal_analyzer.realtime` | Transient live-preview DTOs and the streaming engine (levels, pitch, rolling stats, sibilants, quality, resonance, ring buffer, recorder). Packets are separate from `AnalysisResult`; finalization submits captured audio back through the normal job pipeline. |
| `vocal_analyzer.models` | Mostly-frozen dataclasses: `AnalysisResult` and its substructures, plus `ranges` (reference bands), `profiles` (goal-profile overlays), `timeline`/`transcription` (alignment + transcript payloads), and `acoustics` (shared constants) |
| `vocal_analyzer.summaries` | **`metric_registry.build_metric_displays`** — the single profile-aware metric-display contract every surface renders — and **`interpreter.generate_summary`** → a short data-only narrative using reference-band framing |
| `vocal_analyzer.pipeline` | **`run_analysis_pipeline`** — one complete report (engine analysis, timeline, alignment, metric presentation and charts) from explicit adapter inputs; shared by the native web runtime and the browser (Pyodide) runtime, so it sits above `engine` and `summaries` |
| `vocal_analyzer.exercises` | Guided realtime voice exercises: typed definitions/models, an adaptive library seeded from the user's own history, target profiles, and frame/session scoring |
| `vocal_analyzer.perception` | Optional PVQD CAPE-V voice-quality perception model (feature export, ridge model, prediction, validation) gated behind the `[perception]` extra |
| `vocal_analyzer.visualizations` | Shared vowel-space / per-vowel SVG chart builders consumed by the HTML report and the web dashboard |
| `vocal_analyzer.storage` | **`JobStore`** — SQLite job index plus `jobs/<id>/job.json`, `result.json`, and audio sidecars; **`enrollments`** stores user speaker references |
| `vocal_analyzer.web` | FastAPI app factory, REST/benchmark/realtime/docs routers, request/response DTOs (`web/dto`), structured error envelope, SSE job events, preferences/UI-catalog/practice-record stores, and the static mount that serves the Vite build of the TypeScript UI (see §7b) |

The **`benchmarks/`** tree at repo root is a **sibling** to `src/`: it imports `vocal_analyzer` as a library and adds corpus download, normalization, batch runs, baselines, and history logging. Its Python modules and committed public baseline JSON ship in the wheel so the benchmark dashboard can import/read them from an installed environment. Generated caches, run artifacts, private-local data, perf fixtures, and audio payloads stay excluded.

---

## 5. Internal module dependency (implementation appendix, drift-prone)

This section is intentionally **implementation-shaped**.
It shows the main direct `vocal_analyzer.*` imports among the analysis core
(library layers, not third-party). It is **not exhaustive** — the `web/dto`,
`exercises`, and `visualizations` modules consumed by the `web` API modules, and the many
leaf edges into `models.results`, are collapsed for legibility. Arrows read
"imports". Update it when modules move, split, merge, or invert dependencies.

```mermaid
flowchart BT
    app[cli.app]
    analyze_cmd[cli.analyze_cmd]
    history_cmd[cli.history_cmd]
    display[cli.display]
    webapi[web API modules]
    pipe[pipeline]

    analyzer[engine.analyzer]
    audio[engine.audio]
    pitch[engine.pitch]
    formants[engine.formants]
    formant_analysis[engine.formant_analysis]
    vowel_seg[engine.vowel_segments]
    vowel_form[engine.vowel_formants]
    voiceq[engine.voice_quality]
    hnr[engine.harmonicity]
    intensity[engine.intensity]
    coherence[engine.coherence]
    sibilants[engine.sibilants]
    timeline[engine.timeline]
    transcription[engine.transcription]
    neural[engine.neural.*]
    perception[perception.pvqd_voice_quality]

    registry[summaries.metric_registry]
    interpreter[summaries.interpreter]
    jobs[storage.jobs]
    enroll[storage.enrollments]
    results[models.results]
    ranges[models.ranges]
    profiles[models.profiles]

    app --> analyze_cmd
    app --> history_cmd
    analyze_cmd --> analyzer
    analyze_cmd --> display
    analyze_cmd --> registry
    analyze_cmd --> interpreter
    analyze_cmd --> jobs
    history_cmd --> display
    history_cmd --> jobs
    webapi --> analyzer
    webapi --> timeline
    webapi --> vowel_form
    webapi --> transcription
    webapi --> registry
    webapi --> interpreter
    webapi --> jobs
    webapi --> enroll
    webapi --> pipe
    pipe --> analyzer
    pipe --> timeline
    pipe --> registry
    pipe --> interpreter

    analyzer --> audio
    analyzer --> pitch
    analyzer --> formants
    analyzer --> formant_analysis
    analyzer --> voiceq
    analyzer --> hnr
    analyzer --> intensity
    analyzer --> coherence
    analyzer --> sibilants
    analyzer --> neural
    analyzer --> perception
    analyzer --> enroll
    analyzer --> profiles
    analyzer --> results

    formants --> pitch
    formants --> vowel_seg
    formants --> formant_analysis
    vowel_seg --> pitch
    coherence --> profiles
    coherence --> results
    registry --> voiceq
    registry --> profiles
    interpreter --> profiles
    display --> registry
    jobs --> results
    perception --> results
    pitch --> results
    voiceq --> results
    sibilants --> results
    timeline --> results
    transcription --> results
    registry --> results
```

---

## 6. Analysis pipeline (sequence)

High-level path from file to `AnalysisResult`:

Analysis is a **two-phase** flow: `prepare_analysis_workspace` builds the
reusable Praat state, then `analyze_workspace` runs the extractors in order.

```mermaid
sequenceDiagram
    participant CLI as analyze_cmd / web.analysis_runtime
    participant AF as analyze_file
    participant A as analyze_sound
    participant PW as prepare_analysis_workspace
    participant AW as analyze_workspace

    CLI->>AF: Path, AnalysisConfig
    AF->>A: load_audio → Sound, config
    A->>PW: validate + clipping + extract_pitch_frame_track + SNR + prepare formants
    PW-->>A: AnalysisWorkspace (Parselmouth objects kept here)
    A->>AW: workspace, config
    Note over AW: formants → voice quality (+ CPPS, LTAS, jitter/shimmer)<br/>→ sibilants → speaker similarity → HNR → intensity<br/>→ warnings → F0–tilt coherence → metric_evidence<br/>→ optional PVQD CAPE-V perception
    AW-->>A: AnalysisResult
    A-->>AF: AnalysisResult
    AF-->>CLI: AnalysisResult
```

Most extractors are best-effort: speaker similarity, PVQD perception, and the
optional voice-quality complements degrade to `None` (with a reason code in
`metric_evidence`) rather than failing the whole analysis.

**Formant modes:** `whole` preserves voiced-frame medians (continuity baseline for history and benchmarks). `per_vowel` adds vowel nuclei, stability weighting, and optional aggregates. `both` runs both; `FormantResult` exposes flat `f1_median` / `f2_median` / `f3_median` from **whole-recording first** when present, so downstream UX stays stable.

The local web path prepares an internal `AnalysisWorkspace` for each recording.
It owns the original sound, preprocessed analysis sound, validated audio info,
clipping fraction, pitch result and frame track, voiced-frame info, effective
pitch bounds, selected formant ceiling, and the prepared Praat Burg formant
object when the sample rate permits. `AnalysisResult` stays serialization-safe:
Parselmouth objects remain in the workspace only, while result models contain
plain payload data. Timeline extraction and transcript segment formants consume
that workspace so the web UI does not recompute pitch or Burg formants after
the main analysis step.

Realtime microphone feedback follows the contract in
[`docs/design/realtime-feedback.md`](design/realtime-feedback.md). It publishes
transient live and rolling packets for UI feedback, then writes a WAV and
submits a normal job on stop. Realtime packets are never stored as
`AnalysisResult` payloads, and the batch report remains the canonical source
for history, comparisons, and benchmark calibration.

Whisper transcription resolves a backend before running:
`engine/transcription.py:resolve_whisper_backend` maps the operator-facing
`auto` / `faster-whisper` / `mlx` choice to a concrete implementation, where
`auto` selects the MLX backend (`engine/_whisper_mlx.py`) on macOS arm64 when
`mlx-whisper` is installed and falls back to faster-whisper
(`engine/_whisper_faster.py`) otherwise. The faster-whisper path uses a
process-local model cache keyed by `(model_name, device, compute_type)`, with
locking around construction and per-model transcription. This is intentionally
an in-memory runtime cache; it does not change what the CLI/web output. The
cache is capped at the single most recently used model so the web model selector
does not accumulate every model size in memory.

---

## 7. Data model (conceptual)

```mermaid
erDiagram
    Job ||--o| AnalysisResult : result
    AnalysisResult ||--|| AudioInfo : has
    AnalysisResult ||--|| PitchResult : has
    AnalysisResult ||--|| FormantResult : has
    AnalysisResult ||--|| HarmonicityResult : has
    AnalysisResult o|o| IntensityResult : optional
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

`audio_info`, `pitch`, `formants`, and `harmonicity` are always present; most of
the remaining substructures are `None` when their extractor was disabled, not
applicable, or could not run. (`intensity` is the exception — an
`IntensityResult` is always attached, but its `mean_db` can be `None` on
failure.) `VoiceQualityResult` carries the structured
descriptive metrics plus CPPS, the LTAS scalars, and local jitter/shimmer;
`VoiceQualityPerceptionResult` carries the optional PVQD CAPE-V predictions; and
`metric_evidence` is a per-metric-key map of `MetricEvidence` (confidence +
reason codes) consumed by every renderer.

Serialization: `AnalysisResult.to_dict()` produces JSON-friendly analysis payloads. Durable web and CLI runs are stored as `JobStore` records with a SQLite index plus JSON sidecars. Legacy flat formant keys are still accepted on read (`FormantResult.from_dict`) for older result payloads.

---

## 7a. API contract guarantees

The routes under `web/api.py`, the focused `web/*_api.py` modules, and
`web/benchmark_api.py` honour
three cross-cutting contracts that apply to all `/api/*` paths.

**Stored-blob schema versioning.** Every durable job blob under
`jobs/<id>/job.json` and every sidecar `result.json` carries a top-level
`schema_version` field. The current value is `"2"`. A blob carrying any
other value raises `UnsupportedSchemaVersionError`, which the route
handlers map to `CODE_SCHEMA_UNSUPPORTED` with `details.found` and
`details.expected`. Legacy `history.json` and `sessions/<id>/web_result.json`
trees are consumed only by `vocal-analyzer migrate`.

**Measurement versions and durable attempts.** `analysis_method_version`
tracks metric definitions separately from the blob schema; absent legacy
versions mean method 1. History, comparison and benchmark consumers refuse
unqualified deltas across changed methods. Each job submission also reserves a
persisted attempt number. Workers must match that attempt when writing progress,
results, terminal state or embedding sidecars. Writes take SQLite's `BEGIN
IMMEDIATE` writer reservation and land each blob through `atomic_write_text`;
reads take no reservation. Migration prefers current job blobs and respects
deletion receipts; CLI saved audio is copied into the managed job directory
unless `--no-save-audio` is selected. See
[the job lifecycle](design/job-lifecycle.md).

**Structured error envelope.** HTTP API errors under `/api/` go through
`web/errors.py:api_error_response` and follow this shape:

```json
{
  "code":    "validation_failed",
  "message": "pitch_floor: Input should be greater than or equal to 40",
  "error":   "pitch_floor: Input should be greater than or equal to 40",
  "details": { "errors": [ ... ] }
}
```

`code` is a stable machine-readable slug from the `CODE_*`
constants in `web/errors.py`; an AST-based test
(`tests/test_web/test_error_codes.py`) enforces that every
`ApiError(code=...)` call site uses one of those names. `message`
is the human-readable text. `error` duplicates `message` for
clients that read `data.error`. `details` is optional and carries
error-code-specific context (e.g. the offending `metric` for
`unknown_metric`).

FastAPI-driven validation failures (e.g. from `Query(ge=, le=)`)
go through the same envelope via the
`RequestValidationError` handler registered in
`web/app.py:create_app`. HTTP exceptions (including unknown routes and wrong
methods) and unhandled exceptions under `/api/` also use this envelope;
unhandled errors return a generic message and are logged server-side. The
OpenAPI 422 responses declare `ApiErrorEnvelope`. User docs and static files
are outside this API contract: unknown docs pages return `{"error": "Unknown
docs page"}`, and a corrupt docs manifest returns `{}` with status 500.
Both API validation paths share
`web/errors.py:format_pydantic_message` for prefix stripping and
field-name aliasing, and `scrub_pydantic_errors` to strip the
non-JSON-serializable `ctx.error` (a raw `ValueError`) from
custom-validator failures.

**Settings DTO.** `web/dto/analysis_settings.py:AnalysisSettings`
is the single contract for the per-analysis settings fields. Both
`POST /api/v1/jobs` and `POST /api/v1/sessions/{id}/jobs` consume it.
Field-level rules (range checks, enum validation, slug
sanitisation, the "blank string means use default" semantic)
live there — not in the route handlers. The model is
`frozen=True` so post-construction mutation cannot bypass the
validators.

---

## 7b. Web dashboard subsystem

The web dashboard is the second product entrypoint over the shared engine.
`web/app.py:create_app` assembles the FastAPI app, registers the
`RequestValidationError` handler that routes 422s through the structured
envelope (§7a), includes the routers below, and mounts the static UI **last** so the
user docs router serves both `/docs` and `/docs/` before the catch-all static
mount. Swagger UI is at `/api/docs`, ReDoc at `/api/redoc`, and the OpenAPI
schema at `/api/openapi.json`:

| Router | Prefix | Role |
|--------|--------|------|
| `web/api.py:router` | `/api/v1` | Config, preferences, practice records, exercises, profiles, `ui/catalog`, `evidence-status`, `docs-links`, and `health`. |
| `web/jobs_api.py:jobs_router` | `/api/v1` | Job upload, status, SSE progress, audio, and held-job submission. Shared worker and durable-job plumbing lives in `web/analysis_runtime.py`. |
| `web/sessions_api.py:sessions_router` | `/api/v1` | Saved-session listing, detail, audio, rerun, and deletion. |
| `web/references_api.py:references_router` | `/api/v1` | Speaker-reference listing, creation, deletion, and the compatibility alias. |
| `web/benchmark_api.py:benchmark_router` | `/api/v1/benchmarks` | **Read-only** regression/perf dashboard data from `benchmarks/.artifacts` and committed baselines. Never drives analysis; guards run-id parsing against path traversal. |
| `web/realtime_api.py:realtime_router` | `/api/v1` | The live-mic WebSocket (§7c). |
| `web/docs_router.py:docs_router` | (none) | Serves the pre-rendered user-docs site from `src/vocal_analyzer/web/docs/en`. |

Static assets are served by `RevalidatingStaticFiles` at `/` with `html=True`
(no-cache revalidation so a redeployed bundle is picked up).

**Engine reuse without recompute.** `web/analysis_runtime.py` builds one `AnalysisWorkspace`
per recording (§6), then the web timeline (`engine/timeline.py`) and
transcript-segment formants (`engine/vowel_formants.py`) consume that workspace
rather than re-running Praat. The browser receives three payloads: the
`AnalysisResult` (scalar metrics + families + evidence), the timeline
(per-metric time series), and the transcript (segments + per-vowel formants).

**Cross-cutting stores and contracts.**

- `web/preferences.py` + `cli/config.py` split web prefs by concern:
  `config.toml` holds scalars (`goal_profile`, `show_classification`, whisper),
  `preferences.json` holds structured prefs (`target_overrides`, per-surface
  `layout`, `display`) via GET/PATCH `/api/v1/preferences`.
- `web/ui_catalog.py` is the block catalog; `validate_layout` rejects unknown
  block types, duplicates, and over-cap layouts against GET `/api/v1/ui/catalog`.
- `web/practice_records.py` is a lightweight, capped practice-summary store
  (records can link a full analysis session).
- `web/docs_registry.py` maps each metric to its user-docs URL; a CI test fails
  if a new metric ships without a docs pointer.

**Request security.** When `VOCAL_WEB_SECRET` is set, HTTP mutations and realtime
WebSocket handshakes require the key. The browser sends the WebSocket key in a
credential subprotocol, which the server does not echo; origin checks alone are
not authentication. Live configuration bounds are checked before allocation.
Audio routes enforce managed-root containment, fixed MIME types, `nosniff` and
a sandbox CSP; unverified artifacts download as attachments. See
[the realtime API](api/realtime.md) for the wire contract.

**Static UI (the `§7b` anchor referenced in §4).** The front-end is strict
TypeScript under the repository's top-level `web/app/`, built by Vite
(`vite.config.ts`, `make web-build`) from the page shell in
`src/vocal_analyzer/web/static/index.html` into `src/vocal_analyzer/web/build/`,
which is the directory FastAPI serves. It has four hash-routed surfaces — Home
(`#home`), Analyze/Studio (`#analyze`), Practice (`#practice`), Settings
(`#settings`) — plus a developer benchmark dashboard and the realtime dashboard.
Studio code is in `web/app/studio/`; pure UI logic lives in ES modules
(`*-logic.ts`, `*-math.ts`) that are tested without a DOM. Rendering builds
nodes with `createElement`/`textContent` (not raw-HTML setters). Styling is
Tailwind v4 compiled to the committed `web/static/dist/app.css` bundle.

The UI calls one `ApplicationOperations` interface
(`web/app/application/`). The build-time `VITE_APPLICATION_MODE` selects its
implementation:

- `http` (default): calls the FastAPI routers above.
- `browser`: the static browser product. Analysis runs in a Web Worker
  (`web/app/worker/`) on Pyodide with a pinned WASM build of Parselmouth
  (`web/browser-runtime/`); sessions, recordings and preferences are stored in
  IndexedDB and OPFS (`web/app/storage/`); the runtime is installed as a
  hash-verified package that a service worker serves offline
  (`web/app/packages/`). Speaker-embedding and transcription code in
  `web/app/inference/` is not yet connected to the surfaces.
  Releases are assembled by `web/deploy/` and published to Cloudflare Pages; see
  [the Pages release guide](deploy/browser-pages-release.md).

## 7c. Realtime live-preview subsystem

`vocal_analyzer.realtime` is a self-contained streaming engine with no batch or
cloud dependencies. `realtime/analyzer.py:StreamingAnalyzer` accepts PCM frames
and, on a fixed hop, emits frozen `RealtimePacket`s (`realtime/models.py`,
schema `realtime-packet-v2`) built from per-concern modules: `levels`
(RMS/peak/clipping), `pitch` (FFT autocorrelation preview F0), `rolling_stats`
(trailing-window F0 percentiles, IQR, % voiced), and the experimental
`sibilants`, `quality`, and `resonance` proxies. `ring_buffer.py` provides the
bounded buffer + fixed-hop frame scheduler; `recorder.py:PcmRecorder` streams
PCM to a temp WAV in parallel.

Three metric tiers carry deliberately different trust:

1. **Live frame** (≈20 ms hop): level, peak, clipping, voicing, preview F0.
2. **Rolling** (trailing window): F0 stats plus experimental sibilant/quality/
   resonance estimates, all carrying confidence labels and reason codes.
3. **Final** (batch job): the canonical `AnalysisResult` after Stop.

When the F0 continuity prior overrides a frame's strongest period, the live
frame adds the stable `pitch_ambiguous` reason. The contextual `f0_hz` may hold
the gauge for at most 100 ms. A bounded odd-harmonic check then detects a
persisting lower-octave conflict; while it lasts the free estimate is displayed
but remains ambiguous. The conflict itself is bounded: it clears the moment the
reading stops being octave-related to the disputed candidate (or goes
unvoiced), and never outlives its 1 s budget. Ambiguous frames are excluded
from pitch distributions, the rolling-confidence denominator, and every
scoring/saved-preview consumer — but acoustic `% voiced` still counts them
(uncertainty about *which* octave is not uncertainty about voicing). The final
batch job remains independent and canonical.

The web glue lives in `web/realtime_api.py` (WebSocket at
`/api/v1/realtime/ws`) and `web/realtime_sessions.py`. `RealtimeSession` runs the
analyzer on a worker thread behind bounded input/output queues that drop under
backpressure and report the drop counts; `RealtimeSessionManager` caps active
sessions (default 2). A session auto-finalizes on a 30 s idle or 10 min wall
timeout. On **Stop**, the recorder finalizes a WAV and the server submits a
**normal** analysis job, returning a `job_id` the client follows over the usual
SSE event stream; **Discard** removes the capture with no job. Preview packets
are never stored as `AnalysisResult` — the separation is enforced by type and
schema, not policy. See [`docs/design/realtime-feedback.md`](design/realtime-feedback.md)
and [`docs/api/realtime.md`](api/realtime.md).

---

## 8. CLI capability flows (semi-stable)

This section is more stable than a file-level flowchart, but still
implementation-adjacent. Keep the user-visible capability flow stable, and only
update the wording when command behavior materially changes.

```mermaid
flowchart LR
    subgraph analyze [analyze]
        A1[resolve audio input + config]
        A2[run analysis engine]
        A3[render output rich/json/md/html]
        A4[persist session optional]
    end

    subgraph history [history]
        H1[load recent sessions]
        H2[render_history]
    end

    subgraph compare [compare]
        C1[resolve two analysis sources]
        C2[render_comparison]
    end

    subgraph transcribe [transcribe]
        T1[resolve backend]
        T2[Whisper transcript + word timing]
    end

    subgraph serve [serve]
        S1[launch local FastAPI app via uvicorn]
    end

    subgraph config [config show/set]
        G1[read/write config.toml scalars]
    end

    subgraph refs [enroll-reference / list-references]
        R1[compute + store / list speaker enrollments]
    end

    subgraph migrate [migrate]
        M1[upgrade legacy local job/session data]
    end
```

The `analyze`, `history`, and `compare` flows are the stable user core; `serve`
exposes the web subsystem (§7b/§7c); `transcribe`, `enroll-reference` /
`list-references` cover the optional transcription and speaker-similarity tiers;
`config` edits the persisted scalar defaults; and `migrate` is a one-shot
upgrade for older on-disk data.

---

## 9. Benchmark harness (separate subsystem)

Purpose: **reproducible regression** on a normalized public seed corpus without coupling that machinery to the wheel.

```mermaid
flowchart LR
    Manifest[manifest_public.py]
    Download[download.py]
    Normalize[normalize.py]
    Controls[controls.py]
    Run[run.py]
    Compare[compare.py]
    Baselines[baselines/public/]
    Artifacts[.artifacts/runs/]

    Manifest --> Download
    Download --> Normalize
    Manifest --> Normalize
    Controls --> Run
    Normalize --> Run
    Run --> Artifacts
    Run --> Compare
    Baselines --> Compare
```

`benchmarks/run.py` calls **`analyze_file`**, **`build_metric_displays`**, and **`generate_summary`** to mirror production semantics. **`benchmarks/normalize.py`** strips corpus-specific variance; **`benchmarks/compare.py`** handles stability checks and baseline blessing. Benchmark reference-band overlays track the current scientific metric set (`pitch`, `formant_dispersion`), while structured voice quality, raw F1/F2/F3, legacy `spectral_tilt`, HNR, and aggregate sibilant moments remain in the payload as descriptive continuity metrics. Aggregate benchmark comparisons intentionally **drop** raw `vowel_segments` / `vowel_summaries` after normalization (see project rules) so comparisons stay on stable aggregate metrics; sibilants serialize only aggregate moments and coverage, never raw frames or segments.

`benchmarks/perf/run.py` is the local performance harness. In addition to the
historical acoustic analysis timings, it can measure web-equivalent phase
timings and real CLI subprocess timings with `--include-web`, `--include-cli`,
and `--include-transcription`. These perf runs intentionally do not use
persisted result caching. If a persisted analysis-result cache is added later,
the perf harness should keep it disabled by default so benchmark numbers reflect
real computation rather than cache hits.

## 10. Methodology notes

- **Pitch** uses Praat's autocorrelation algorithm (`to_pitch_ac`, `very_accurate=True`) with a speaker-adaptive two-pass window based on De Looze & Hirst (2008). Variability is measured in semitones, which eliminates the Hz-scale artifact that inflates apparent female pitch range (Pépiot 2014).
- **Formant dispersion** is computed via least-squares regression of observed formant medians against their integer indices, producing the mean formant spacing (Δf). This follows the Reby & McComb (2003) regression method rather than adjacent-spacing averages, and VTL is then derived from that regression slope using the Fitch (1997) formula. Whole-recording analysis uses corridor optimization when voiced frames are available: each candidate Burg ceiling is costed by median-normalised track roughness plus an identity-continuity term that penalises F1–F3 medians far from the consensus of the other ceilings, and a plausibility floor excludes candidates whose medians are impossible (out of band, above the ceiling, misordered or too closely spaced) before ranking. Helper flows without voiced-frame context fall back to the legacy 5000/5250/5500 Hz pitch-guided heuristic.
- **Voice quality** is stored as structured descriptive metrics (`H1*-A3*`, corrected H1*-H2*, and raw H1-H2 fallback, in that preference order; residual H1* is retired for new analysis and retained only in historical payloads) plus a legacy `spectral_tilt` alias for compatibility. Corrections use Iseli, Shue & Alwan Eq. 1 at the actual sample rate; CPPS, LTAS, jitter and shimmer are extracted independently of harmonic-correction success. These values are interpreted descriptively and are not overlaid on the pitch/resonance-proxy reference bands.
- **HNR** is extracted via Praat's cross-correlation method (`to_harmonicity_cc`) and shown descriptively only; the actual gender gap in HNR is 0–3 dB (Goy et al. 2013), too small for reliable band-based interpretation.
- **Resonance estimators.** Whole-recording OLS dispersion, timeline F1–F3 spacing and live LPC F1–F3 spacing are separately named. Timeline/live estimates do not inherit offline reference bands. Practice records carry the estimator ID; the resonance exercise is observational and unscored because fixture offsets do not support the old 90 Hz tolerance. See [resonance estimators](science/resonance-estimators.md).
- **Resonance proxy.** Whole-recording formant dispersion and VTL are shown as a size/resonance proxy for trend tracking. Formant-dispersion categories have less direct perceptual validation than speaking F0; treat them as tracking cues rather than clinical cutoffs.
- **Source-filter coupling** at high F0 (>200 Hz) can degrade Burg LPC formant estimates due to sparse harmonic sampling (Titze 2008). This limitation is inherent to the analysis method and should be considered when interpreting results for higher-pitched voices.
- **Goal profiles.** `models/profiles.py` exposes `VoiceGoalProfile` and four built-ins (`feminine_reference`, `masculine_reference`, `androgynous_reference`, `custom_tracking_only`). Profiles select default personal targets and reference overlays; personal target edits do not alter immutable reference classifications. They do **not** affect acoustic extraction. The active profile travels on `AnalysisConfig.goal_profile` and is stored on each `AnalysisResult` so saved analyses re-render with the same overlay. `summaries/metric_registry.py:build_metric_displays` is the single threading point — every output surface (CLI, HTML, web JSON, markdown) inherits profile-awareness through that call. Tracking-only profiles have no target bands or classifications. Gender coding is display-only and resolved per surface; web payloads retain classification, while CLI output honors its configured flag.
- **F0 / spectral-tilt coherence.** `engine/coherence.py:compute_f0_tilt_coherence` compares the percentile position of median F0 against the preferred spectral-tilt measure (corrected H1*-H2*, falling back to raw H1-H2 unless suppressed at high F0). It uses `MetricRanges.position()` against the active profile's pitch and spectral_tilt bands and reports a classification (matched / neutral / divergent) plus the score. The result rides on `AnalysisResult.f0_tilt_coherence` (None when input is missing). Confidence is attached via `_build_metric_evidence`'s `f0_tilt_coherence` key: when the record exists, confidence is the worse of pitch / voice_quality with their reasons merged and deduped. When the record is None, the evidence is `unavailable` with `insufficient_data` prepended to the union of upstream reasons, so the UI can still cite the real cause (e.g. `correction_failed`, `high_f0_suppression`). Renderers consume the tile through a new `MetricCategory.COHERENCE` slot in the metric registry — no separate render path.
- **LTAS-derived measures.** `engine/voice_quality.py:extract_ltas_measures` computes one Praat LTAS (100 Hz bandwidth) per recording and derives three optional scalars: alpha ratio (1-5 kHz mean minus 50 Hz-1 kHz mean), Hammarberg index (max 0-2 kHz minus max 2-5 kHz), and spectral slope (OLS fit of bin dB vs log2(f) across 100 Hz-5 kHz). The values land on `VoiceQualityResult` as `alpha_ratio_db`, `hammarberg_index_db`, and `spectral_slope_db_per_oct`; they are descriptive complements that do not participate in the preferred-metric chain on `preferred_value()`. `analyze_sound` calls the helper only above the existing `LOW_SAMPLE_RATE_SKIP_HZ` (16 kHz) threshold so Hammarberg's 2-5 kHz band stays inside Nyquist. When voice_quality is otherwise present but all three LTAS fields end up None, `_build_metric_evidence` adds `ltas_unavailable` to the voice_quality reasons without degrading confidence — LTAS is a complement, not a gate. The metric registry emits three SECONDARY tiles (`alpha_ratio`, `hammarberg_index`, `spectral_slope`) auto-rendered by the dashboard surfaces; the CLI display and HTML detailed-results add an inline LTAS line / dl rows alongside the existing CPPS hardcoding.
- **Optional neural inference (tier 3).** `engine/neural/` is the
  opt-in infrastructure for ONNX-backed models, following the
  three-tier extractor recommendation (Parselmouth → librosa DSP →
  optional ONNX). Importing the package itself never pulls
  `onnxruntime`; `engine.neural.is_available()` defers the import to
  call time and always returns a bool without raising.
  `load_inference_session(manifest, path)` requires onnxruntime
  first — so a user missing the extra gets the
  `uv sync --extra neural` hint before any file/integrity feedback
  — then verifies the artifact's sha256 against a
  `NeuralModelManifest` before returning a standard
  `onnxruntime.InferenceSession`. Model files are never bundled —
  callers supply them and the cache helpers
  (`default_model_cache_dir`, `resolve_model_path`) pin the
  `<cache>/models/<name>/<version>/<filename>` layout beneath
  `platformdirs.user_cache_dir("vocal-analyzer")`, overridable via
  `VOCAL_ANALYZER_MODEL_CACHE` (whitespace-only values fall through
  to the default). Versioning is explicit: each manifest carries a
  `version` tag that appears in the cache path, so swapping a model
  to a new revision produces a new directory instead of silently
  overwriting previous weights. `onnxruntime` is a `[neural]` extra
  only: default installs keep today's footprint, and no production
  import path reaches onnxruntime without the caller explicitly
  using the neural API.
- **Sibilant-like fricatives.** `engine/sibilants.py:extract_sibilant_moments` is a dependency-free, NumPy-only heuristic. Batch analysis first uses the canonical 16 kHz resampling and fixed 1–8 kHz moment band so preprocessing choices cannot change the definition. It frames audio at 25 ms with a 10 ms hop, applies a Hamming window, gates candidates by high-band energy ratio, absolute high-band floor, zero-crossing rate, sample rate, and proximity to voiced frames, then merges candidate frames into short segments. Segments below the /s/-like CoG floor are rejected so lower-band frication does not masquerade as /s/. The public payload is `AnalysisResult.sibilants: SibilantResult | None`, containing aggregate CoG, spread, skewness, kurtosis, segment count, total duration, and method only. `AnalysisConfig.sibilant_method` defaults to `energy`; `off` disables extraction; `word_gated` narrows the same spectral detector to transcript word windows or aligned `/s z/` phone windows when a phone layer is present. `_build_metric_evidence` publishes the `sibilants` confidence key with `heuristic_detector`, `word_gated`, `phone_gated`, `no_sibilant_detected`, `sample_rate_below_16khz`, `low_snr`, `sibilant_low_coverage`, and timing-unavailable reasons. The default heuristic path is capped at moderate; timing-gated paths can reach high only when timing and spectral evidence agree. The metric registry emits CoG as SECONDARY and the remaining moments as DETAIL; web, Markdown, rich CLI, and HTML reports inherit that path or add matching detail rows where they still bypass the registry.
- **Speaker similarity (opt-in, user-enrolled).** `engine/neural/speaker_embedding.py:compute_speaker_embedding` runs the pinned WeSpeaker VoxCeleb ResNet34 LM checkpoint (manifest: `WESPEAKER_VOXCELEB_RESNET34_MANIFEST`) on a Kaldi-style 80-bin log-mel fbank (`engine/neural/features.py:compute_fbank_features`, pure numpy) and L2-normalises the 256-d output so `engine/neural/speaker_similarity.py:cosine_similarity` reduces to a dot product. References are user-enrolled JSON files under `platformdirs.user_data_dir("vocal-analyzer") / "enrollments"` (`storage/enrollments.py`); no default references ship because a bundled reference would turn a tracking cue into a judgement against someone else's voice. `AnalysisConfig.speaker_similarity_method` defaults to `"off"` — the feature requires both a user-downloaded ONNX file and a named enrollment. `engine/neural/speaker_similarity.py:resolve_speaker_similarity` walks one gate chain for both the native and browser adapters (method, reference, sample rate, `neural.is_available()`, model-file presence, enrollment load, model-vs-manifest match, embedding integrity) and emits one of thirteen reason codes on failure — `speaker_similarity_disabled`, `no_reference`, `sample_rate_below_16khz`, `onnxruntime_not_available`, `model_not_downloaded`, `model_not_installed` (browser build, which ships no speaker model), `enrollment_not_found`, `enrollment_malformed`, `embedding_model_mismatch`, `model_integrity_mismatch`, `audio_too_short`, `embedding_unusable`, `inference_failed` — which `_build_metric_evidence` packages into `MetricEvidence`. Confidence caps at **moderate** on success with a single `descriptive_cue` reason; this is tracking against a user's own enrollment, not speaker verification. See `docs/neural/wespeaker.md` for the download command, expected sha256, and enrollment workflow.
- **Intensity, CPPS, and perturbation.** `engine/intensity.py:extract_intensity` reports mean intensity from Praat's intensity contour; it is uncalibrated (relative dB), so it is descriptive context for within-recording comparison, not an absolute loudness measure. `engine/voice_quality.py:extract_cpps` adds smoothed cepstral peak prominence as a periodicity/clarity cue, and `extract_perturbation_measures` adds local jitter and shimmer. All three are descriptive complements landing on `IntensityResult` / `VoiceQualityResult`; none are overlaid on the reference bands.
- **PVQD voice-quality perception (optional, corpus-scoped validation).** `perception/pvqd_voice_quality.py:predict_pvqd_voice_quality` applies a packaged ridge artifact to four CAPE-V targets (severity, roughness, breathiness and strain). Its `uncertainty_mae` is a model-level validation MAE, not an individual confidence interval. Prediction requires a matching feature schema, compatible measurement methods, at least 80% finite features, finite HNR/CPPS/jitter/shimmer, and usable signal quality. Partial eligible feature vectors receive an experimental evidence tier. Refusals preserve specific reasons in `metric_evidence`; disabled prediction and a missing artifact are distinct cases. The shipped method-1 model refuses newly corrected method-2 harmonic inputs with `incompatible_model` pending reviewed model promotion. Validation is limited to the documented PVQD CAPE-V task; it does not establish perceived gender, clinical diagnosis or outcomes. The `[perception]` extra contains training dependencies; runtime prediction itself uses the committed JSON coefficients and NumPy.
- **Metric display registry.** `summaries/metric_registry.py` is the single contract for *how* a metric is shown: `build_metric_displays` returns one `MetricDisplay` per metric key, tagged with a `MetricFamily` (Pitch / Resonance / Weight & quality / Spectral & sibilants / Other) and a `MetricCategory` (PRIMARY / COHERENCE / SECONDARY / DETAIL / WARNING). Each family declares one canonical default key (resonance = `formant_dispersion`). Because every surface (CLI, HTML, web JSON, Markdown, benchmarks) renders from this one call, a label/family/category change propagates everywhere and stays profile-aware.

## 11. External dependencies (implementation snapshot)

Keep this section updated when the runtime stack or packaging contract changes.

Core runtime (always installed):

| Dependency | Role |
|------------|------|
| `praat-parselmouth` | Praat bindings: `Sound`, pitch, formants, harmonicity, intensity, and spectrum analysis |
| `typer` | CLI parsing and command composition |
| `rich` | Terminal formatting, tables, spectrum-style UI |
| `platformdirs` | OS-appropriate `user_data_dir` for `jobs.db`/`jobs/` and `user_cache_dir` for neural model files; `VOCAL_ANALYZER_DATA_DIR` and `VOCAL_ANALYZER_CONFIG_DIR` (`storage/paths.py`) override the data and config roots for a whole process |
| `numpy` | Transitive (via parselmouth) / used across engine numeric paths |

Optional extras (`uv sync --extra <name>`; `make sync` installs `web` + `transcribe` + `neural`):

| Extra | Packages | Role |
|-------|----------|------|
| `web` | `fastapi`, `uvicorn`, `websockets`, `python-multipart` | The local dashboard: app, routers, realtime WebSocket, multipart uploads |
| `transcribe` | `faster-whisper`; `mlx-whisper` (macOS arm64) | Whisper transcription backends; `auto` prefers MLX on Apple Silicon |
| `neural` | `onnxruntime` | Tier-3 inference (WeSpeaker speaker embedding); never imported at package load — deferred to `is_available()` / `load_inference_session()` |
| `perception` | `openpyxl`, `scikit-learn`, `statsmodels` | PVQD perception model **training/build** only; runtime applies a committed JSON artifact |
| `validation-comparators` | `librosa`, `opensmile` | Offline benchmark comparator exports (e.g. openSMILE jitter/shimmer anchors) |

**Python:** `>=3.11` per `pyproject.toml`.

---

## 12. Operational and quality attributes

| Concern | Notes |
|---------|--------|
| **Portability** | CLI plus optional local dashboard; SQLite is embedded and file-backed |
| **Privacy** | All data local; job history path is standard user data dir |
| **Testability** | `analyze_sound` avoids file I/O; engine tests use `Sound` objects |
| **Performance** | Batch benchmarks are offline developer workflow; no SLA defined for interactive CLI |
| **Extensibility** | New output formats hook in `cli/display.py`; new storage implements patterns in `storage/`; new metrics extend `engine/` + `models/results.py` + `ranges` + `summaries/metric_registry` + `interpreter` (see the metric-change checklist in `CONTRIBUTING.md`) |

---

## 13. Suggested reading order for code review (implementation appendix)

This is a current onboarding route through the codebase, not a permanent
architectural truth.

1. `src/vocal_analyzer/engine/analyzer.py` — orchestration contract  
2. `src/vocal_analyzer/models/results.py` — payload shape  
3. `src/vocal_analyzer/models/ranges.py` — perception mapping  
4. `src/vocal_analyzer/summaries/interpreter.py` — user-facing semantics  
5. `src/vocal_analyzer/cli/analyze_cmd.py` — end-to-end user path  
6. `benchmarks/run.py` + `benchmarks/compare.py` — regression story  

## 14. Critical invariants

These rules are the most important architectural constraints to keep in mind when changing the system:

| Invariant | Why it matters |
|-----------|----------------|
| `analyze_sound()` is the computation boundary | It keeps the core engine testable without file I/O and is the preferred programmatic API |
| `analyze_file()` owns file loading only | CLI and benchmarks can share the same analysis semantics once a `Path` becomes a `Sound` |
| Whole-recording formants remain the baseline aggregate | History, flat payload fields, and benchmark comparisons stay stable even when per-vowel analysis is enabled |
| Per-vowel formants are additive, not a replacement baseline | The project can improve precision without breaking historical comparability |
| Benchmark comparisons normalize away raw `vowel_segments` and `vowel_summaries` | Stability checks focus on aggregate metrics instead of inherently noisy segment-level detail |
| `benchmarks/` is a sibling subsystem with a narrow wheel payload | Dashboard imports and public baseline JSON work after install; generated/private/audio payloads stay out of the wheel |
| Product persistence is local `JobStore` data under `platformdirs` | The local CLI/dashboard stays privacy-preserving and operationally simple |
| CLI and web share one engine; both produce the same `AnalysisResult` | Analysis semantics never fork by entrypoint, so history/comparison/benchmarks stay comparable across surfaces |
| Realtime preview packets are never persisted as `AnalysisResult` | Live values are transient and unvalidated; a stopped session re-enters the normal batch job path for the canonical report |
| `summaries/metric_registry.build_metric_displays` is the single metric-display contract | A metric's label, family, category, and profile-awareness change in one place and propagate to every surface |
| Web prefs split: scalars in `config.toml`, structured prefs in `preferences.json` | Keeps CLI-relevant defaults and web-only layout/display state from entangling; layouts are catalog-validated |

## 15. Change impact matrix

When an architect is assessing a proposal, this table shows the usual blast radius:

| If you change... | Expect to touch... | Hidden coupling to remember |
|------------------|--------------------|-----------------------------|
| Pitch extraction logic | `engine/pitch.py`, `models/results.py`, `models/ranges.py`, `summaries/interpreter.py`, tests | `formants` depends on `VoicedFrameInfo` produced by pitch extraction |
| Formant methodology | `engine/formants.py`, `engine/vowel_segments.py`, `models/results.py`, `cli/display.py`, benchmark tests | Whole-recording remains the continuity baseline even when `per_vowel` changes |
| User-facing metric interpretation | `models/ranges.py`, `summaries/interpreter.py`, `cli/display.py`, tests | Benchmarks also derive classifications from the same range definitions |
| Session/history behavior | `storage/jobs.py`, `cli/history_cmd.py`, web API tests | `history`, `compare`, and dashboard sessions all read completed analyze jobs |
| CLI contract or output shape | `cli/app.py`, `cli/analyze_cmd.py`, `cli/history_cmd.py`, `cli/display.py`, CLI tests | Markdown/JSON/rich output modes share the same `AnalysisResult` payload |
| Metric display (label/family/category) | `summaries/metric_registry.py`, `web/docs_registry.py`, `tests/test_web/test_docs_registry.py`, surface tests | One registry feeds CLI, web JSON, HTML, Markdown, and benchmarks; a new metric also needs a docs pointer |
| Web API or DTO contract | `web/api.py`, `web/*_api.py`, `web/analysis_runtime.py`, `web/results_view.py`, `web/dto/*`, `web/errors.py`, `docs/api/openapi.json` (`make openapi`), `tests/test_web/*` | The OpenAPI artifact is CI-checked; the structured error envelope and `AnalysisSettings` rules are the single contract for forms |
| Realtime preview behavior | `realtime/*`, `web/realtime_api.py`, `web/realtime_sessions.py`, `docs/api/realtime.md`, realtime tests | Packets stay separate from `AnalysisResult`; finalization must still submit a normal job |
| Benchmark corpus composition | `benchmarks/manifest_public.py`, `download.py`, `normalize.py`, `controls.py`, regression docs | Public baselines and relation checks may need recalibration |
| Benchmark pass/fail policy | `benchmarks/tolerances.py`, `benchmarks/compare.py`, baseline bundles, regression tests | Re-blessing baselines should happen in a dedicated reviewable change |

## 16. Repo landmarks for architectural review (implementation appendix)

These landmarks are current file anchors that help a reviewer navigate the
present tree. Update them when the code layout changes.

| Landmark | Path | Why review it |
|----------|------|---------------|
| CLI entrypoint | `src/vocal_analyzer/cli/app.py` | Shows the full CLI command surface |
| Web entrypoint | `src/vocal_analyzer/web/app.py`, `web/api.py`, and `web/*_api.py` | Router composition and the REST surface; job orchestration lives in `web/analysis_runtime.py` |
| Core orchestration | `src/vocal_analyzer/engine/analyzer.py` | Defines the canonical analysis pipeline |
| Data contract | `src/vocal_analyzer/models/results.py` | Central serialization and compatibility boundary |
| Metric display contract | `src/vocal_analyzer/summaries/metric_registry.py` | The single profile-aware metric-display registry feeding every surface |
| Interpretation policy | `src/vocal_analyzer/summaries/interpreter.py` | Explains how raw metrics become the plain-English summary |
| Realtime boundary | `src/vocal_analyzer/realtime/analyzer.py` and `web/realtime_sessions.py` | The live-preview engine and its handoff back to the batch pipeline |
| Persistence boundary | `src/vocal_analyzer/storage/jobs.py` | Defines all durable job and session behavior |
| Regression harness | `benchmarks/run.py` and `benchmarks/compare.py` | Captures how the team evaluates change safety |
| Corpus policy | `benchmarks/manifest_public.py` | Encodes the benchmark suite's intentional coverage |

Diagrams use [Mermaid](https://mermaid.js.org/); they render on GitHub/GitLab and in many Markdown preview tools.
