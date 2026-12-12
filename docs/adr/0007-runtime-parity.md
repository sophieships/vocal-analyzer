# ADR-0007: Installed and browser runtimes share one analysis entry, presentation layer, and parity gate

**Status:** Accepted (saved-report profile rule superseded by [ADR 0010](0010-saved-reports-use-current-bands.md))

## Problem

Running the installed FastAPI server and the static browser Pyodide worker through separate orchestration or presentation paths causes identical audio inputs to produce divergent reports, error handling, or provenance.

## Decision

1. **One analysis pipeline:** Both the installed server (`src/vocal_analyzer/web/analysis_runtime.py`) and the browser worker (`web/browser-runtime/browser_entry.py`) enter through `src/vocal_analyzer/pipeline.py:run_analysis_pipeline`, which stamps the provenance block ([ADR 0004](0004-provenance-stamp.md)) and delegates acoustic extraction to `engine/analyzer.py:analyze_workspace`. The CLI calls `native_inference.analyze_file` with the same provenance helper. No analysis rule exists in only one runtime.
2. **One report presentation:** Both runtimes present saved reports through `summaries/presentation.py` (`present_json` in the browser worker; matching payload shape from the installed server), using the current goal profile and band overrides ([ADR 0010](0010-saved-reports-use-current-bands.md)).
3. **Uniform speaker-vector save failure handling:** If saving a speaker embedding vector fails, both runtimes still complete the analysis job without the vector, record the failure in `job.speaker_vector_error` (`{code: "speaker_vector_save_failed", message: ...}`), and recompute the vector on the next similarity-trajectory read (earliest session or enrolled reference).
4. **Expanded cross-runtime parity gate:** `spikes/praat_browser/compare.py` (run by `.github/workflows/browser-runtime.yml`) requires identical decoded sample rates and mono float32 samples across the completed cases in the 25-fixture suite. It compares 31 aggregate metrics within `METRIC_TOLERANCES` and requires exact equality for metric displays, evidence, summaries, settings, method versions, provenance (excluding `runtime`), and saved-report presentation. Live-path parity is enforced separately by the Rust core gate ([ADR 0012](0012-rust-estimator-core.md)).

## Rejected options

- **Documenting runtime differences as permanent exceptions:** Rejected because every allowed divergence multiplies surface bugs and breaks user trust when moving backups between installed and browser versions.
- **Treating the browser worker as the reference runtime:** Rejected because the installed Python runtime owns the benchmark baselines and continuity history.

## Verification

`browser-runtime.yml` runs `spikes/praat_browser/compare.py` on every runtime change and release; unit tests verify identical presentation and speaker-vector failure handling in both adapters.

## Revisit trigger

An intentionally single-runtime feature (such as a server-only Whisper model or browser-only storage capability), which must be declared explicitly via `CAPABILITY_UNAVAILABLE` rather than silent divergence.
