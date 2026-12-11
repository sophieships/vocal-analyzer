# ADR-0013: Method versions depend only on code and settings, never recording branches

**Status:** Accepted

## Problem

Previously, `analysis_method_versions` varied with data-dependent runtime branches (`reduced_order_search_ran` when a coarse formant corridor winner had wide bandwidth, or fallback when corridor search had too few voiced frames). Two recordings analyzed with identical code and settings therefore received different method stamps, causing Compare to report false `"Method changed"` mismatches and Progress trends to break lines even after re-analysis.

## Decision

1. **Settings-only method stamps:** `src/vocal_analyzer/engine/method_versions.py:analysis_method_versions` takes only configuration flags—`ceiling_search` (`optimize_formant_ceiling` enabled with no fixed `max_formant`) and `per_vowel_only` (`formant_mode == "per_vowel"`). Current version numbers live in `engine/method_versions.py` and [`docs/design/measurement-methods.md`](../design/measurement-methods.md).
2. **Branch outcomes are diagnostics, not versions:** Per-recording branch choices (`ceiling_search_ran`, `reduced_order_search_ran`, `f4_refit_adopted`) are stored as additive diagnostic booleans on `FormantResult` (`models/results.py`), defaulting to `None` when reading older stored blobs without bumping `schema_version` ([ADR 0003](0003-durable-formats-and-migrations.md)).
3. **Compare checks stored formant settings:** Alongside method versions, Compare inspects `max_formant_hz`, `optimize_formant_ceiling`, and `formant_mode` from `provenance.analysis_settings` (falling back to top-level `analysis_settings` on older blobs, [ADR 0004](0004-provenance-stamp.md)). When both readings record a setting and their values differ, Compare displays `"Method changed"` and offers Re-analyze on the resonance headline (leaving pitch comparable when pitch versions match).
4. **Stored reports keep their original stamps:** Existing stored blobs are never relabeled in place; re-analyzing updates a recording to current stamps.
5. **PVQD perception compatibility:** The packaged PVQD model pins one exact stamp set and refuses mismatched method versions; recordings whose diagnostics show `reduced_order_search_ran`, `f4_refit_adopted`, or missing diagnostics receive the `experimental` evidence tier (`perception/pvqd_voice_quality.py`).

## Rejected options

- **Maintaining a comparability equivalence table between branch stamps:** Rejected because Compare, Progress, CLI, and benchmarks would all need extra lookup logic and every future method bump would multiply table rows.
- **Restamping existing stored blobs on read:** Rejected because it destroys historical evidence on pre-diagnostic blobs and breaks pinned sidecar fixture digests ([ADR 0003](0003-durable-formats-and-migrations.md)).
- **Recording branch flags only inside `provenance`:** Rejected because PVQD inference and benchmark rows consume `AnalysisResult` directly without the provenance wrapper.

## Verification

`tests/test_engine/test_analyzer_method_versions.py` verifies identical method-version maps across all combinations of branch flags under one `AnalysisConfig`. Compare tests verify `"Method changed"` triggers on differing stored formant settings even when resonance method versions match.

## Revisit trigger

Adding a third configuration setting that alters formant estimation (requiring a broader settings-keyed version design), or moving saved-analysis stamping into the Rust core ([ADR 0012](0012-rust-estimator-core.md)).
