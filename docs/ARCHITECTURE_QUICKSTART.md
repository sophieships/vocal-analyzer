# vocal-analyzer architect quickstart

This is the fastest way to understand the repository without reading the entire implementation.

Reading rule: treat the diagrams and maps in this doc set as **concept-first**. File paths are examples that help you navigate the current tree, but the architecture is defined by responsibilities, seams, and invariants.

## 30-second summary

`vocal-analyzer` is a **local-first Python CLI plus FastAPI dashboard** for offline voice analysis. It loads a local audio file, extracts acoustic metrics via **Parselmouth/Praat**, maps those metrics into research-derived perception ranges, renders user-facing output, and stores web jobs plus saved CLI analyses in a local SQLite index with JSON/audio sidecars. The dashboard adds upload analysis, a live-mic **practice** surface, history/comparison, and a developer benchmark view — all over the same engine, with no hosted service.

The repository has two major halves:

- `src/vocal_analyzer/`: the installable product (CLI + web + a shared engine)
- `benchmarks/`: a local-first regression harness that batch-runs the product against normalized public audio corpora

## Mental model

```mermaid
flowchart LR
    User[User / developer] --> CLI[vocal-analyzer CLI]
    User --> Browser[Local browser]
    Browser <--> Web[FastAPI dashboard + realtime WS]
    CLI --> Engine[Analysis engine]
    Web --> Engine
    Web --> Realtime[Realtime live-preview engine]
    Realtime -->|Stop → WAV → normal job| Engine
    Engine --> Praat[Parselmouth / Praat]
    Engine --> Result[AnalysisResult]
    Result --> Registry[Metric display registry]
    Result --> Summary[Plain-English summary]
    Result --> Display[Rich / JSON / Markdown / web output]
    Result --> Storage[Local JobStore jobs and sessions]
    Engine --> Bench[Benchmark harness reuses engine]
```

## Repo map

Implementation note: this table is a **navigation aid**, not the canonical architecture. Update it when directories move or responsibilities are redistributed.

| Path | What lives here | Why it matters |
|------|------------------|----------------|
| `src/vocal_analyzer/cli/` | Typer commands and renderers | The CLI user-facing surface |
| `src/vocal_analyzer/web/` | FastAPI app, REST/benchmark/realtime/docs routers, DTOs, static vanilla-JS UI | The dashboard user-facing surface |
| `src/vocal_analyzer/engine/` | Audio validation, pitch, formants, voice quality, intensity, coherence, sibilants, transcription, orchestration (+ `engine/neural`) | Core computation and the main extension seam |
| `src/vocal_analyzer/realtime/` | Streaming live-preview engine (transient packets) | Live-mic feedback; separate from batch results |
| `src/vocal_analyzer/models/` | `AnalysisResult`, metric ranges, goal profiles, timeline/transcript models | Analysis serialization contract and policy boundary |
| `src/vocal_analyzer/summaries/` | Metric display registry + plain-English summary text | The single metric-display contract; converts analysis into guidance |
| `src/vocal_analyzer/exercises/` | Guided realtime exercises (definitions, adaptive library, scoring) | Practice-surface targets seeded from user history |
| `src/vocal_analyzer/perception/` | Optional PVQD CAPE-V voice-quality perception model | The one externally-validated perception tier |
| `src/vocal_analyzer/visualizations/` | Shared vowel-chart SVG builders | Reused by the HTML report and web dashboard |
| `src/vocal_analyzer/storage/` | SQLite job index, JSON sidecars, speaker enrollments | Durable local product state |
| `benchmarks/` | Corpus manifests, normalization, controls, runs, comparisons, perf | Regression safety net and baseline management |
| `tests/` | Unit/integration/regression coverage | Mirrors the major runtime and benchmark modules |
| `docs/` | Architecture material | Entry point for human reviewers and maintainers |

## Core runtime flow

1. `cli/analyze_cmd.py` collects flags and creates `AnalysisConfig`.
2. `engine/analyzer.py` calls `load_audio()`, then `prepare_analysis_workspace()` runs `validate_audio()` and the pitch pass.
3. `extract_pitch_frame_track()` + `summarize_pitch_frame_track()` produce the `PitchResult` and `VoicedFrameInfo` reused downstream.
4. Optional transcript/alignment work builds word, phone, and vowel
   timing layers when the selected backend can provide them.
5. `extract_formants()` consumes `VoicedFrameInfo` and runs `whole`,
   `per_vowel`, or `both`; aligned vowel intervals are additive inputs
   when present.
6. `extract_hnr()` computes descriptive clarity context, and `extract_corrected_voice_quality()` computes the structured descriptive voice-quality metrics while preserving the legacy `spectral_tilt` alias.
7. The engine returns one `AnalysisResult`.
8. `summaries/metric_registry.py:build_metric_displays` produces the profile-aware per-metric display set, and `summaries/interpreter.py:generate_summary` produces the plain-English paragraph.
9. `cli/display.py` (or the web/HTML/Markdown renderers) render from those displays.
10. `storage/jobs.py` optionally persists a completed analyze job to local history.

## What is architecturally special here

- The repo stays local-first. The web UI uses FastAPI and a local SQLite job index, but there is no hosted multi-user service.
- The **CLI and the web app are two entrypoints over one shared engine** — neither owns analysis semantics, so both produce the same `AnalysisResult`.
- **Realtime live-mic preview** is a separate transient subsystem: it streams unvalidated preview packets, then on Stop writes a WAV and submits a normal batch job. Preview packets are never persisted as `AnalysisResult`.
- `summaries/metric_registry.py` is the single metric-display contract feeding every surface (CLI, web JSON, HTML, Markdown, benchmarks).
- `analyze_sound()` is the clean computation seam and should stay reusable and test-friendly.
- The formant pipeline has **two modes**:
  - whole-recording: historical continuity baseline
  - per-vowel: more precise but additive
- Alignment has **three layers**:
  - transcript words: available when transcription succeeds
  - phones: optional backend-provided intervals
  - vowels: optional phone subset used by per-vowel analysis
- Benchmarks are a **separate subsystem** that reuses the product as a library rather than duplicating analysis logic.
- Comparison logic intentionally strips raw per-vowel segment detail so benchmark stability tracks only the stable aggregate metrics.
- Reference-band overlays are currently applied to `pitch` and `formant_dispersion` (the resonance proxy); voice quality, raw F1/F2/F3, semitone variability, and HNR remain descriptive context. Bands are reference overlays, not clinical cutoffs.

## Key invariants

- Whole-recording formants back the flat `f1_median` / `f2_median` / `f3_median` fields whenever available.
- Whole-recording resonance metadata (`f4_median`, `formant_ceiling_hz`, `formant_dispersion_hz`, `vtl_cm`) stays attached to the whole-recording baseline when present.
- Per-vowel analysis is additive and must not silently redefine historical benchmark or history semantics.
- Phone/vowel alignment layers are timing aids only. They must not be
  presented as pronunciation scoring, accent assessment, speaker
  verification, or validated perceptual claims.
- Realtime preview packets are transient and are never stored as
  `AnalysisResult`; the batch report stays canonical for history,
  comparison, and benchmarks.
- All surfaces render from `summaries/metric_registry.build_metric_displays`,
  so metric label/family/category/profile changes happen in exactly one place.
- Web prefs split by concern: scalar defaults in `config.toml`, structured
  per-surface layout/display in `preferences.json` (catalog-validated).
- `benchmarks/` remains a sibling subsystem, but its Python modules and
  committed public baseline JSON ship in the wheel so the dashboard works
  from an installed environment.
- Generated benchmark caches, artifacts, private-local data, perf fixtures,
  and audio payloads stay outside the packaged wheel.
- Product state is local-only under `platformdirs.user_data_dir("vocal-analyzer")`, with `jobs.db`, `jobs/<id>/job.json`, `result.json`, and audio artifacts.
- The benchmark harness emits structured artifacts under `benchmarks/.artifacts/` and committed baselines under `benchmarks/baselines/public/`.

## Change review checklist

If you are reviewing a design or PR, ask these questions first:

1. Does it preserve the `analyze_sound()` computation boundary?
2. Does it keep whole-recording formants as the continuity baseline when both formant modes exist?
3. Will it change the serialized `AnalysisResult` or durable `JobStore` shape?
4. Does it require updating range classification or summary text?
5. Will it invalidate benchmark baselines, tolerances, or normalization assumptions?
6. Does it add user-visible output that should appear in rich, JSON, and Markdown modes?

## Best files to read next

Implementation note: this is a current reading order through today's tree, so it should be refreshed when files move or the main orchestration seam changes.

1. `src/vocal_analyzer/engine/analyzer.py`
2. `src/vocal_analyzer/models/results.py`
3. `src/vocal_analyzer/summaries/metric_registry.py` (and `interpreter.py`)
4. `src/vocal_analyzer/cli/analyze_cmd.py`
5. `src/vocal_analyzer/web/app.py`, then `web/api.py` and the focused
   `web/jobs_api.py`, `web/sessions_api.py`, and `web/references_api.py` routers
   (`web/analysis_runtime.py` owns worker and durable-job orchestration)
6. `benchmarks/run.py` + `benchmarks/compare.py`

## Verification commands

```bash
uv run pytest -q
uv run ruff check src tests benchmarks
```

## Companion docs

- `docs/ARCHITECTURE.md`: full architecture reference with diagrams
- `docs/architecture-map.html`: interactive visual system map
- `BENCHMARKS.md`: benchmark workflow and artifact policy
