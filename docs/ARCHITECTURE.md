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
10. [Critical invariants](#10-critical-invariants)
11. [Change impact](#11-change-impact)

---

## 1. Summary

`vocal-analyzer` analyses a voice recording with Parselmouth (Praat), maps the
measurements onto research-derived reference bands and the user's own targets, and
renders the result in a web UI of four pages and a CLI. The same
Python engine runs in two places: in a local FastAPI server (the installed app, also used
by the CLI) and, compiled with Pyodide, in a Web Worker in the browser (the browser
version, a static site). The browser version keeps recordings and results in the browser
on the user's device; the installed app keeps them on the computer that runs its server,
which the user can also open from another device.

The repository has three parts: `src/vocal_analyzer/` (the Python product), `web/` (the
TypeScript UI, browser worker, storage and release tooling) and `benchmarks/` (a
local-first regression harness that runs the product as a library against normalized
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
    Realtime -->|Stop: WAV becomes a job, analyzed now or on Save| Engine
    Engine --> Praat[Parselmouth / Praat]
    Engine --> Result[AnalysisResult]
    Result --> Registry[Metric display registry and summary]
    Result --> Storage[(JobStore or browser store)]
    Bench[benchmarks/] --> Engine
```

In the installed app the browser talks only to the app's own FastAPI server over same-origin
HTTP, Server-Sent Events (job progress) and a WebSocket (live preview). In the browser
version the static site serves code and the runtime package; analysis and storage run
on the device. In the installed app, Whisper and WeSpeaker are optional and loaded on
demand: Whisper downloads a model's weights on first use when they are not cached, and
WeSpeaker needs its ONNX model installed beforehand.

Questions to ask of any change:

1. Does it keep `analyze_sound()` as the computation boundary?
2. Does it keep whole-recording formants as the continuity baseline?
3. Does it change the serialized `AnalysisResult`, the `JobStore` shape or a measurement
   method version (`docs/design/measurement-methods.md`)?
4. Does it need new reference-band, summary or user-guide text?
5. Will it move benchmark baselines, tolerances or normalization?
6. Does it behave the same in the installed app and the browser version?

| Aspect | Choice |
|--------|--------|
| **Product shape** | Single-user. Installed app: CLI plus a local FastAPI server. Browser version: the same UI as a static site with the engine in a Web Worker. No hosted multi-user service |
| **Core computation** | Python orchestration around Parselmouth for F0, formants, HNR, intensity and spectral measures; NumPy-only sibilant heuristics; optional ONNX speaker embedding and Whisper transcription |
| **Domain logic** | Reference bands (`models/ranges.py`), goal profiles (`models/profiles.py`), the metric display registry (`summaries/metric_registry.py`) and plain-English summaries (`summaries/interpreter.py`). Acoustic cues are correlates of perception, not determinants |
| **Persistence** | Installed: SQLite job index plus JSON and audio sidecars under the OS user data directory, `config.toml` and `preferences.json`. Browser: IndexedDB and OPFS |
| **Regression** | Checkout-only `benchmarks/`; the wheel ships the artifact reader and public baselines |

The CLI and server need Python 3.11 or later with builds of NumPy, Parselmouth and the native
Rust binding for the platform, and use Python's embedded SQLite; the browser version needs
WebAssembly, workers, IndexedDB and OPFS. Non-goals: multi-tenant storage, cloud sync, a
hosted streaming service, clinical certification and an interactive performance SLA
(`benchmarks/perf/` tracks timing and memory).

---

## 2. Containers

The CLI, the FastAPI app and the browser worker are entrypoints over one shared library
core (`engine`, `pipeline`, `realtime`, `models`, `summaries`). None of them owns analysis
semantics, so a recording analyzed with the same settings gets the same acoustic
measurements on every path; the inputs an adapter can supply (transcription, alignment,
speaker inference) and per-run fields such as the timestamp can differ, and the browser
release gate compares the two within declared tolerances. The CLI renders
through Rich, JSON, Markdown and HTML writers and reads the same `JobStore` as the server;
the server's routers are listed in [the web application design](design/web-application.md) and its stores are `JobStore`, `config.toml` and
`preferences.json`.

A stopped live session does not persist its preview packets: it writes a WAV and creates
a normal analysis job, or a held job whose analysis starts when the user chooses Save, so
history, comparison and benchmarks stay anchored on the batch `AnalysisResult`. The benchmark router is read-only and never drives analysis.

---

## 3. Packages

| Path | Role |
|------|------|
| `vocal_analyzer.cli` | Typer app and commands (`analyze`, `history`, `compare`, `config`, `transcribe`, `serve`, `doctor`, `warm-whisper`, `enroll-reference`, `list-references`, `migrate`); Rich, JSON, Markdown and HTML output |
| `vocal_analyzer.engine` | Audio I/O, pitch, formants (whole-recording and per-vowel), voice quality, CPPS, LTAS, jitter and shimmer, HNR, intensity, F0–tilt coherence, sibilant moments, optional transcription and alignment. `analyzer.analyze_sound` / `analyze_file` are the main API |
| `vocal_analyzer.engine.neural` | Optional ONNX infrastructure (model manifest, cache, session) and the WeSpeaker embedding and cosine similarity. Importing it never imports `onnxruntime`; `is_available()` defers that to call time. Model files are never bundled; they live under `platformdirs.user_cache_dir`, overridable with `VOCAL_ANALYZER_MODEL_CACHE` |
| `vocal_analyzer.pipeline` | `run_analysis_pipeline`: one complete report (analysis, timeline, alignment, metric presentation, charts) from explicit adapter inputs, shared by the server and the browser worker |
| `vocal_analyzer.realtime` | Live-preview packet models, PCM transport, the take recorder, and `core_analyzer.py`, the server's adapter to the Rust core |
| `vocal_analyzer.models` | Dataclasses: `AnalysisResult` (mutable, like `AudioInfo`) and its parts, `ranges`, `profiles`, timeline and transcription payloads |
| `vocal_analyzer.summaries` | `metric_registry.build_metric_displays`, the one profile-aware display contract every report surface renders (CLI history and the benchmark view read result fields directly); each family has one canonical default field (`docs/design/presentation-policy.md`). `interpreter.generate_summary` writes the plain-English summary |
| `vocal_analyzer.exercises` | Guided practice exercises: definitions, an adaptive library seeded from the user's history, target profiles, scoring |
| `vocal_analyzer.perception` | The PVQD CAPE-V voice-quality model. Runtime prediction uses committed JSON coefficients and NumPy; the `[perception]` extra is for training only |
| `vocal_analyzer.visualizations` | Vowel-space SVG builders for the HTML report and the web UI |
| `vocal_analyzer.storage` | `JobStore` (SQLite index plus `jobs/<id>/job.json`, `result.json`, audio); `enrollments` for speaker references; `paths` honors `VOCAL_ANALYZER_DATA_DIR` and `VOCAL_ANALYZER_CONFIG_DIR` |
| `vocal_analyzer.web` | FastAPI app factory, routers, DTOs, error envelope, SSE job events, preferences, UI catalog and practice-record stores, user-guide router, static mount |
| `web/app/` | The TypeScript UI, the `ApplicationOperations` interface and its two implementations, the browser worker, storage and package installer ([web application](design/web-application.md)) |
| `web/browser-runtime/`, `web/deploy/` | The pinned Pyodide/Parselmouth WASM build and the Pages release assembly |

`benchmarks/` is a sibling of `src/` that imports `vocal_analyzer`
([BENCHMARKS.md](../BENCHMARKS.md)).

Optional extras: `web`, `transcribe` (faster-whisper; mlx-whisper on macOS arm64),
`neural` (onnxruntime), `perception` (training only) and `validation-comparators`.

---

## 4. Browser version

Decided in September 2026 (epic #569) and first served on 2026-09-23. It now has separate
production and preview deployments ([docs/deploy/browser-site.md](deploy/browser-site.md)).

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
- **Limits accepted:** analysis and live capture stop at 5 minutes, and device RAM and storage
  can set a lower bound; closing the tab can
  interrupt work; the shipped code and models are public; native-only features
  (transcription, forced alignment, the CLI) stay in the installed app.

---

## 5. Analysis pipeline

Analysis has two phases: `prepare_analysis_workspace` builds the reusable Praat state,
then `analyze_workspace` runs the extractors in order.

```mermaid
sequenceDiagram
    participant C as native_inference.analyze_file / pipeline
    participant PW as prepare_analysis_workspace
    participant AW as analyze_workspace

    C->>PW: Sound (the CLI loads it with load_audio), AnalysisConfig
    Note over PW: validate + clipping + pitch frame track + SNR + prepare formants
    PW-->>C: AnalysisWorkspace (Parselmouth objects stay here)
    Note over C: resolve speaker similarity (native ONNX, or supplied by the browser)
    C->>AW: workspace, config, speaker outcome
    Note over AW: formants → voice quality (+ CPPS, LTAS, jitter/shimmer)<br/>→ sibilants → HNR → intensity → warnings<br/>→ F0–tilt coherence → metric_evidence → extraction-failure warnings<br/>→ resonance scale → optional PVQD CAPE-V perception
    AW-->>C: AnalysisResult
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
formants read it instead of rerunning Praat. `AnalysisResult` stays serialization-safe:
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
    AnalysisResult ||--o| IntensityResult : has
    AnalysisResult ||--o| VoiceQualityResult : optional
    AnalysisResult ||--o| SibilantResult : optional
    AnalysisResult ||--o| VoiceQualityPerceptionResult : optional
    AnalysisResult ||--o| SpeakerSimilarityResult : optional
    AnalysisResult ||--o| F0TiltCoherence : optional
    AnalysisResult ||--o{ MetricEvidence : "metric_evidence map"
    FormantResult ||--o| WholeRecordingFormantAnalysis : optional
    FormantResult ||--o| PerVowelFormantAnalysis : optional
    PerVowelFormantAnalysis ||--o{ VowelSegment : contains
    PerVowelFormantAnalysis ||--o{ VowelClassSummary : contains
```

`audio_info`, `pitch`, `formants` and `harmonicity` are always present; a new analysis
also always has `intensity` (`intensity.mean_db` can be `None`), and an older stored result
can lack it. The other parts are `None` when their extractor was
off, not applicable or failed. `metric_evidence` maps each metric key to a confidence and
reason codes that every renderer reads. `AnalysisResult.to_dict()` gives the JSON payload;
`FormantResult.from_dict` still reads legacy flat formant keys.

---

## 7. API contract guarantees

These apply to every `/api/*` HTTP route; the realtime WebSocket has its own frames and
close codes ([api/realtime.md](api/realtime.md)). The route reference is [api/README.md](api/README.md)
and the committed `api/openapi.json`.

**Stored-blob schema version.** Every `jobs/<id>/job.json` and `result.json` carries
`schema_version` (currently `"2"`). Any other value raises
`UnsupportedSchemaVersionError`, returned as `CODE_SCHEMA_UNSUPPORTED` with
`details.found` and `details.expected`. Only `vocal-analyzer migrate` imports
legacy `history.json` and `sessions/<id>/web_result.json`.

**Measurement versions and attempts.** `analysis_method_version` versions metric
definitions separately from the blob schema
([measurement-methods.md](design/measurement-methods.md)); history, comparison and
benchmarks refuse unqualified deltas across a method change. Each job submission reserves
an attempt number that workers must match when they write progress, results or terminal
state. Those writes take SQLite's `BEGIN IMMEDIATE` reservation and go to disk through
`atomic_write_text`. The optional speaker-embedding sidecar is a separate write that checks
the attempt first, so a retry that starts between the check and the write can race it. See [the job lifecycle](design/job-lifecycle.md).

**Error envelope.** Errors under `/api/` go through `web/errors.py:api_error_response`
(shape in [api/README.md](api/README.md#errors)); `code` comes from the `CODE_*` constants
and `error` repeats `message` for clients that read `data.error`. FastAPI validation errors,
HTTP exceptions (unknown routes, wrong methods) and unhandled exceptions use the same
envelope; unhandled errors return a generic message and are logged. `format_pydantic_message` and
`scrub_pydantic_errors` are shared by both validation paths. The user guide and static
files are outside this contract.

**Settings DTO.** Frozen `web/dto/analysis_settings.py:AnalysisSettings` owns per-analysis
settings and field rules for `POST /api/v1/jobs` and `POST /api/v1/sessions/{id}/jobs`.

---

## 8. Web application

[design/web-application.md](design/web-application.md) covers the FastAPI app and its routers,
the stores, request security, the TypeScript UI and its two `ApplicationOperations`
implementations.

---

## 9. Realtime live preview

The live estimators are the Rust core `rust/crates/vocal-core` (ADR 0012), which the
server runs through `realtime/core_analyzer.py` and the browser through WebAssembly. It
takes PCM frames and, on a fixed hop, emits `RealtimePacket`s (`realtime-packet-v2`):
levels, pitch, rolling stats and experimental sibilants, quality and resonance.
`recorder.py:PcmRecorder` writes the take to a WAV.

| Tier | Contents |
|------|----------|
| Live frame (about 20 ms hop) | Level, peak, clipping, voicing, preview F0 |
| Rolling (trailing window) | F0 statistics and experimental sibilant, quality and resonance estimates, each with confidence and reasons |
| Final (batch job after Stop) | The canonical `AnalysisResult` |

When the F0 continuity prior overrides a frame's strongest period, the frame carries
`pitch_ambiguous`. A bounded odd-harmonic check detects a lasting lower-octave conflict,
which clears when the reading stops being octave-related to the disputed candidate and
never outlasts 1 s. Ambiguous frames are left out of pitch distributions, rolling
confidence and scoring, but still count toward `% voiced`.

Installed app: `web/realtime_api.py` serves the WebSocket and `web/realtime_sessions.py`
runs each `RealtimeSession` on a worker thread behind bounded queues that drop and count
under backpressure; `RealtimeSessionManager` caps active sessions (default 2), and a
session ends after 30 s idle or 10 min. On **Stop** the server submits a normal job and
returns its `job_id`, with `held` set when the analysis waits for the user's Save;
**Discard** removes the unsaved take. See
[realtime-feedback.md](design/realtime-feedback.md) and [api/realtime.md](api/realtime.md).

---

## 10. Critical invariants

| Invariant | Why it matters |
|-----------|----------------|
| `prepare_analysis_workspace()` and `analyze_workspace()` are the computation boundary; `analyze_sound()` chains them and `analyze_file()` adds loading | The engine stays testable without I/O, and every entrypoint shares one analysis |
| Whole-recording formants are the baseline; per-vowel formants are additive | History, flat payload fields and benchmarks stay comparable |
| Benchmark comparisons drop raw `vowel_segments` and `vowel_summaries` | Stability checks look at aggregates, not noisy segment detail |
| CLI, server and browser worker share one batch engine; the browser release gate compares their measurements within declared tolerances | Acoustic measurements never fork by entrypoint; the inputs an adapter supplies (transcript, alignment, speaker inference) can still change the report |
| Realtime preview packets are never persisted as `AnalysisResult` | Live values are transient; a stopped take goes through the normal job path |
| `build_metric_displays` is the one metric-display contract for reports | A report metric's label, family, category and profile behavior change in one place; live preview, CLI history and the benchmark view have their own presentation |
| Scalars in `config.toml`, structured preferences in `preferences.json` | CLI defaults and web layout state stay separate; layouts are catalog-validated |
| Product data is local only | No account, sync or hosted storage |
| The wheel ships the reader and public baseline data | The installed dashboard reads public baselines and local runs |

---

## 11. Change impact

| If you change... | Expect to touch... | Coupling to remember |
|------------------|--------------------|----------------------|
| Pitch extraction | `engine/pitch.py`, `models/results.py`, `models/ranges.py`, `summaries/interpreter.py` | Formants depend on `VoicedFrameInfo` from pitch extraction |
| Formant method | `engine/formants.py`, `engine/vowel_segments.py`, `models/results.py`, benchmarks | Whole-recording stays the baseline; bump the method version |
| Metric interpretation | `models/ranges.py`, `summaries/interpreter.py`, `cli/display.py` | Benchmarks classify with the same ranges |
| Session or history behavior | `storage/jobs.py`, `cli/history_cmd.py`, web API tests, `web/app/storage/` | CLI history, compare and the web UI read the same jobs |
| Metric display | `summaries/metric_registry.py`, `web/docs_registry.py`, surface tests | One registry feeds every report surface; a new report metric needs a guide entry |
| New metric | `engine/`, `models/results.py`, `ranges`, `metric_registry.py`, `interpreter`, `web/docs_registry.py`, benchmarks | Follow `.claude/skills/metric-change/SKILL.md` |
| Web API or DTO | `web/*_api.py`, `web/analysis_runtime.py`, `web/dto/*`, `web/errors.py`, `docs/api/openapi.json` (`make openapi`) | The OpenAPI artifact is checked in CI; the browser implementation of `ApplicationOperations` must match |
| Realtime preview | `realtime/*`, `web/realtime_*.py`, `web/app/worker/live-*.ts`, `docs/api/realtime.md` | Packets stay separate from `AnalysisResult` on both transports |
| Benchmark corpus or tolerances | `benchmarks/manifest_*.py`, `controls.py`, `benchmark_reader/tolerances.py`, baselines | Rebless in a dedicated, reviewable change ([BENCHMARKS.md](../BENCHMARKS.md)) |

Diagrams use [Mermaid](https://mermaid.js.org/), which GitHub renders.
