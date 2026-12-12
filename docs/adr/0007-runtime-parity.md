# ADR-0007: Installed and browser runtimes share saved measurements, presentation and a parity gate

**Status:** Accepted (saved-report profile rule superseded by [ADR 0010](0010-saved-reports-use-current-bands.md))

## Problem

Running the installed FastAPI server and the static browser worker through separate orchestration or presentation paths causes identical audio inputs to produce divergent reports, error handling, or provenance.

## Decision

1. **Shared saved analysis** uses the Rust core through PyO3 in the installed Python pipeline and through the pinned WebAssembly module in `web/app/worker/saved-analysis.ts`. The hosts own decoding, stage scheduling, report serialization and the [provenance stamp](0004-provenance-stamp.md). Browser Save works offline with the shell. It never installs or starts Pyodide.
2. **One report presentation:** The installed server and browser use the same Rust rules for saved metric displays, prose and F1–F3 timelines ([ADR 0012](0012-rust-estimator-core.md)). The browser adapter calls WebAssembly directly with current bands ([ADR 0010](0010-saved-reports-use-current-bands.md)) and uses the generated Python catalog. Reading an existing report requires no acoustic runtime.
3. **Uniform speaker-vector save failure handling:** If saving a speaker embedding vector fails, both runtimes still complete the analysis job without the vector, record the failure in `job.speaker_vector_error` (`{code: "speaker_vector_save_failed", message: ...}`), and recompute the vector on the next similarity-trajectory read (earliest session or enrolled reference).
4. **Saved report parity** requires exact agreement on decoded mono float32 input. `tests/test_web/test_browser_saved_analysis.py` compares the native report with the worker's serialized Blob, excluding only `analysis.timestamp` and `provenance.runtime`. Cases cover speech, sustained vowels, high pitch, clipping, low signal-to-noise ratio, edited words, speaker embeddings, a reading and resampling. The legacy distribution remains independently buildable.

## Rejected options

- **Documenting runtime differences as permanent exceptions:** Rejected because every allowed divergence multiplies surface bugs and breaks user trust when moving backups between installed and browser versions.
- **Treating the browser worker as the reference runtime:** Rejected because the installed Python runtime owns the benchmark baselines and continuity history.

## Verification

Run `make rust-parity`, `make web-test` and `make test TEST_PATHS=tests/test_web`. The browser suite also checks that a resumed report matches an uninterrupted one.

## Revisit trigger

An intentionally single-runtime feature (such as a server-only Whisper model or browser-only storage capability), which must be declared explicitly via `CAPABILITY_UNAVAILABLE` rather than silent divergence.
