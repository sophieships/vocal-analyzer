# Vocal Analyzer architecture

System boundaries, data flow, persistence, and invariants. Domain terms live in [`GLOSSARY.md`](../GLOSSARY.md), architectural decisions in [`docs/adr/`](adr/README.md), detailed specifications in [`docs/design/`](design/), setup and checks in [`CONTRIBUTING.md`](../CONTRIBUTING.md), and the benchmark harness in [`BENCHMARKS.md`](../BENCHMARKS.md).

## 1. Overview

Vocal Analyzer measures acoustic properties of voice recordings using Rust estimators and Python aggregation, compares measurements against research-derived reference bands and user targets, and presents results through a four-page web UI and a CLI.

The same Python engine runs in two hosts:

- **Installed app:** CLI and local FastAPI server on the user's machine (optionally reachable from another device on the user's tailnet). Uses SQLite (`jobs.db`), JSON/audio sidecars, `config.toml`, and `preferences.json`.
- **Browser version:** Static site on Cloudflare Pages running the same TypeScript UI (`web/app/`) against a Pyodide Web Worker bundling Parselmouth/Praat WebAssembly (`web/browser-runtime/`). Keeps all recordings and settings in IndexedDB and OPFS on the user's device; works offline after one hash-verified analyzer download.

Saved reading presentation, live feedback, Practice exercises and guided plans in both hosts use one Rust core (`rust/crates/vocal-core`), compiled as a PyO3 binding for the server and bare WebAssembly for the browser ([ADR 0012](adr/0012-rust-estimator-core.md)).

```mermaid
flowchart LR
    User[User] --> CLI[vocal-analyzer CLI]
    User --> UI[TypeScript UI]
    UI <-->|installed: HTTP, SSE, WebSocket| Web[FastAPI server]
    UI <-->|browser: worker messages| Worker[Pyodide Web Worker]
    CLI --> Engine[Python analysis engine]
    Web --> Engine
    Worker --> Engine
    Web --> Realtime[Rust live core via PyO3]
    Worker --> RealtimeWasm[Rust live core via WASM]
    Realtime -->|Stop: WAV job| Engine
    RealtimeWasm -->|Stop: WAV job| Engine
    Engine --> Praat[Parselmouth audio I/O]
    Engine --> Core[Saved Rust estimators]
    Engine --> Result[AnalysisResult]
    Result --> Registry[Metric display registry]
    Result --> Storage[(SQLite + sidecars or IndexedDB + OPFS)]
    Bench[benchmarks/] --> Engine
```

**Non-goals:** multi-tenant storage, cloud accounts or sync, a hosted streaming service, clinical certification, or an interactive performance SLA (`benchmarks/perf/` tracks latency and memory).

## 2. Containers and runtime parity

The CLI, FastAPI server, and browser worker are thin entrypoints over one shared library core (`engine`, `pipeline`, `realtime`, `models`, `summaries`). None owns analysis semantics: a recording analyzed with the same settings yields the same acoustic numbers on every path. Adapter-supplied inputs (transcription, alignment, speaker inference) and per-run timestamps can differ; the browser release gate (`spikes/praat_browser/compare.py`) compares installed and browser outputs within declared tolerances ([ADR 0007](adr/0007-runtime-parity.md)).

A stopped live session never persists its preview packets as an `AnalysisResult`. It writes a WAV and submits a normal analysis job (or a held job started on Save) so history, Compare, and benchmarks stay anchored on the batch engine. The benchmark API router is strictly read-only.

The browser worker times transcript edits against stored Whisper words without loading the analyzer. It reads WAV and AIFF samples in chunks. Web Audio decodes compressed formats on the page, where the browser exposes its codecs. Saved analysis receives mono PCM and its sample rate, with the original and stored file hashes kept separately.

**Browser constraints accepted:** analysis and live capture cap at 5 minutes (lower if device RAM/storage constrains it); closing the tab can interrupt active work; shipped code and models are public; one acoustic worker avoids duplicating interpreter memory (live capture takes priority over queued analysis); service workers cache assets only and never run analysis; native-only features (Whisper transcription, forced alignment, CLI) remain in the installed app.

## 3. Package layout

Layering is enforced in CI by `.importlinter` (Python) and `web/.dependency-cruiser.cjs` (TypeScript) ([ADR 0002](adr/0002-target-layering.md)).

| Path | Role |
| --- | --- |
| `src/vocal_analyzer/cli/` | Typer CLI (`analyze`, `history`, `compare`, `config`, `transcribe`, `serve`, `doctor`, `warm-whisper`, `enroll-reference`, `list-references`, `migrate`) and Rich/JSON/Markdown/HTML renderers |
| `src/vocal_analyzer/web/` | FastAPI app factory, routers, DTOs, error envelope, SSE job events, preferences, UI catalog, practice-record store, user-guide router, and static mount ([`design/web-application.md`](design/web-application.md)) |
| `src/vocal_analyzer/pipeline.py` | `run_analysis_pipeline`: builds a complete report (analysis, timeline, alignment, metric presentation, provenance, charts) shared by server and browser worker |
| `src/vocal_analyzer/storage/` | `JobStore` (SQLite index + `jobs/<id>/{job,result}.json` and audio), speaker `enrollments`, edited transcripts, and path resolution honoring `VOCAL_ANALYZER_DATA_DIR` / `VOCAL_ANALYZER_CONFIG_DIR` |
| `src/vocal_analyzer/summaries/` | `metric_registry.build_metric_displays` (single profile-aware display contract for reports), `timeline_resonance.py` (binding for the shared `Resonance (F1–F3)` track rule), `evidence_tiers.py`, `tooltips.py`, and `interpreter.py` |
| `src/vocal_analyzer/realtime/` | Live-preview packet models (`realtime-packet-v2`), PCM transport, `PcmRecorder`, and `core_analyzer.py` (server adapter to Rust core) |
| `src/vocal_analyzer/exercises/` | Practice payload readers, scoring, and the installed adapter to the Rust exercise library ([ADR 0012](adr/0012-rust-estimator-core.md)) |
| `src/vocal_analyzer/visualizations/` | Vowel-space SVG builders for HTML reports and web UI |
| `src/vocal_analyzer/engine/` | Audio I/O, pitch, whole-recording and per-vowel formants, voice quality (CPPS, LTAS, H1\*−H2\*, H1\*−A3\*, jitter/shimmer), HNR, intensity, F0–tilt coherence, sibilant moments, optional Whisper transcription and alignment |
| `src/vocal_analyzer/engine/neural/` | Optional ONNX manifest/cache/session and WeSpeaker cosine similarity; defers `onnxruntime` import until `is_available()`. Models live under `platformdirs.user_cache_dir` (`VOCAL_ANALYZER_MODEL_CACHE`) |
| `src/vocal_analyzer/perception/` | PVQD CAPE-V voice-quality predictor (runtime uses committed JSON coefficients and NumPy; `[perception]` extra is training-only) |
| `src/vocal_analyzer/models/` | Dataclasses (`AnalysisResult`, `AudioInfo`, ranges, profiles, acoustic constants, timeline/transcript payloads); leaf layer with zero upward imports |
| `src/vocal_analyzer/benchmark_reader/` | Wheel-bundled benchmark artifact reader, tolerances, and public baselines ([ADR 0009](adr/0009-benchmarks-outside-the-product.md)) |
| `rust/crates/` | `vocal-core` (pure scalar float64 + `libm` estimators), `vocal-core-py` (PyO3 binding), `vocal-core-wasm` (bare WASM C ABI) |
| `web/app/` | Strict TypeScript UI, `ApplicationOperations` interface and installed/browser adapters, worker host, IndexedDB/OPFS storage, and package installer |
| `web/browser-runtime/`, `web/deploy/` | Reproducible Pyodide/Parselmouth WASM build and Cloudflare Pages release assembly (splits archives under Pages' 25 MiB file limit) |
| `benchmarks/` | Checkout-only regression and validation harness importing `vocal_analyzer` ([`BENCHMARKS.md`](../BENCHMARKS.md)) |

Optional Python extras: `web`, `transcribe` (`faster-whisper`; `mlx-whisper` on macOS arm64), `neural` (`onnxruntime`), `perception` (training only), and `validation-comparators`.

## 4. Analysis pipeline and data model

Batch analysis runs in two phases: `prepare_analysis_workspace` prepares PCM and reusable Rust pitch and Burg tracks, then `analyze_workspace` runs extractors in sequence.

```mermaid
sequenceDiagram
    participant C as native_inference / pipeline
    participant PW as prepare_analysis_workspace
    participant AW as analyze_workspace

    C->>PW: Sound + AnalysisConfig
    Note over PW: validate, clipping, pitch track, SNR, prepare formants
    PW-->>C: AnalysisWorkspace (holds Parselmouth objects)
    Note over C: resolve speaker similarity (native ONNX or browser-supplied)
    C->>AW: workspace, config, speaker outcome
    Note over AW: formants -> voice quality -> sibilants -> HNR -> intensity -> warnings -> coherence -> metric_evidence -> resonance scale -> optional PVQD CAPE-V
    AW-->>C: AnalysisResult
```

- **Best-effort extractors:** Optional extractors (speaker similarity, PVQD perception, voice-quality complements) return `None` with a reason code in `metric_evidence` rather than failing the job.
- **Formant modes:** `whole` computes voiced-frame medians (continuity baseline); `per_vowel` adds stability-weighted vowel nuclei and class aggregates; `both` runs both while keeping flat `f1_median`–`f3_median` anchored on whole-recording medians.
- **Workspace reuse:** `AnalysisWorkspace` keeps Parselmouth objects for timeline and transcript-segment extraction without leaking non-serializable objects into `AnalysisResult`.
- **Transcription backends:** `resolve_whisper_backend` maps `auto`, `faster-whisper`, or `mlx` (`auto` prefers `mlx-whisper` on macOS arm64 when installed; `faster-whisper` caches its most recently loaded model in process).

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

`audio_info`, `pitch`, `formants`, and `harmonicity` are always present; new analyses always include `intensity` (`mean_db` can be `None`), while older stored blobs can omit it. `AnalysisResult.to_dict()` emits the serialized JSON payload; `FormantResult.from_dict()` reads legacy flat formant keys.

## 5. API, storage, and realtime boundaries

- **HTTP contract:** All `/api/*` routes follow [`api/README.md`](api/README.md) and the CI-checked `docs/api/openapi.json` (`make openapi`). Errors use `src/vocal_analyzer/web/errors.py:api_error_response` (`code`, `message`, `error`, optional `details`); static assets and `/docs/` are outside this envelope. Frozen `AnalysisSettings` (`src/vocal_analyzer/web/dto/analysis_settings.py`) owns per-job settings validation.
- **Stored schema and provenance:** `job.json` and `result.json` carry `schema_version: "2"` (mismatches raise `UnsupportedSchemaVersionError` / `CODE_SCHEMA_UNSUPPORTED`), and stored analysis reports (`result.json`, browser `session.result`, CLI `--format json`) carry a top-level `provenance` block ([ADR 0003](adr/0003-durable-formats-and-migrations.md), [ADR 0004](adr/0004-provenance-stamp.md)). `analysis_method_version` versions estimators independently of blob schema ([`design/measurement-methods.md`](design/measurement-methods.md), [ADR 0013](adr/0013-one-method-version-per-estimator.md)). Only `vocal-analyzer migrate` imports legacy `history.json`.
- **Job transitions:** Each job attempt is guarded by compare-and-set `(status, attempt)` updates under SQLite `BEGIN IMMEDIATE` and atomic file writes ([`design/job-lifecycle.md`](design/job-lifecycle.md), [ADR 0011](adr/0011-explicit-lifecycles.md)).
- **Realtime live preview:** `rust/crates/vocal-core` processes PCM frames on a ~20 ms hop and emits `RealtimePacket` (`realtime-packet-v2`) containing live frame level/clipping/voicing/F0 plus trailing-window stats and experimental sibilant, quality, and `Resonance (F1–F3)` estimates. Pitch uses 100 ms of future context. Voiced frames with strong evidence for the octave above carry `pitch_ambiguous` and are excluded from pitch stats/scoring while counting toward `% voiced`. On the installed server, `src/vocal_analyzer/web/realtime_api.py` and `src/vocal_analyzer/web/realtime_sessions.py` run each session behind bounded drop-counting queues (default cap 2 active sessions; 30 s idle / 10 min max timeout). See [`design/realtime-feedback.md`](design/realtime-feedback.md) and [`api/realtime.md`](api/realtime.md).

## 6. Critical invariants

| Invariant | Reason |
| --- | --- |
| `prepare_analysis_workspace()` + `analyze_workspace()` are the computation boundary | Keeps engine testable without I/O and guarantees identical computation across CLI, server, browser, and benchmarks |
| Whole-recording formants are the continuity baseline; per-vowel formants are additive | Preserves comparability across history, flat payload fields, and benchmark baselines |
| Benchmark comparisons strip raw `vowel_segments` and `vowel_summaries` | Stability checks evaluate aggregates rather than noisy segment lists |
| Realtime preview packets are never persisted as `AnalysisResult` | Keeps stored readings anchored on the canonical batch analysis |
| `vocal-core` and the generated display catalog own report metric presentation | Label, family, category, and profile behavior change in one place |
| Scalars live in `config.toml`; structured web state lives in `preferences.json` | Separates CLI defaults from catalog-validated web layouts |
| Product data is local only | No accounts, sync, or hosted user storage |
| Wheel ships `benchmark_reader` and public baselines, never the harness | Installed dashboard reads baselines without pulling downloaders or manifests into product imports |

## 7. Change-impact map

| Change area | Expected files | Coupling to check |
| --- | --- | --- |
| Pitch extraction | `engine/pitch.py`, `models/results.py`, `models/ranges.py`, `summaries/interpreter.py` | Formants consume `VoicedFrameInfo` from pitch extraction |
| Formant method | `engine/formants.py`, `engine/vowel_segments.py`, `models/results.py`, `benchmarks/` | Keep whole-recording baseline; bump method version ([ADR 0013](adr/0013-one-method-version-per-estimator.md)) |
| Metric interpretation | `models/ranges.py`, `summaries/interpreter.py`, `cli/display.py` | Benchmarks classify with the same ranges |
| Storage or history | `storage/jobs.py`, `cli/history_cmd.py`, `web/app/storage/`, web API tests | CLI, server, and browser share stored job semantics |
| Metric display or new metric | `engine/`, `models/results.py`, `models/ranges.py`, `summaries/metric_registry.py`, `src/vocal_analyzer/web/docs_registry.py`, `benchmarks/` | Follow `.claude/skills/metric-change/SKILL.md`; every report metric requires a user-guide link |
| Web API or DTOs | `src/vocal_analyzer/web/*_api.py`, `analysis_runtime.py`, `dto/`, `errors.py`, `docs/api/openapi.json` | Run `make openapi`; match both `ApplicationOperations` adapters |
| Realtime preview | `rust/crates/vocal-core/`, `realtime/`, `src/vocal_analyzer/web/realtime_*.py`, `web/app/worker/live-*.ts`, `docs/api/realtime.md` | Keep packets separate from `AnalysisResult`; verify native/WASM bit identity |
| Benchmark corpus or tolerances | `benchmarks/manifest_*.py`, `controls.py`, `src/vocal_analyzer/benchmark_reader/tolerances.py`, baselines | Rebless in a dedicated commit ([`BENCHMARKS.md`](../BENCHMARKS.md)) |
