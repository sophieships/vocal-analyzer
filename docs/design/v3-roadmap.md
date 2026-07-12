# Metric Model V3 Implementation Roadmap

> **Historical (2026-07):** this roadmap was executed and is kept for
> provenance only. See `metric-model-v3.md` for the decisions it implemented.

## Overview

V3 is intentionally conservative: no extractor swaps, no new classified
metrics, no breaking schema changes. The implementation is a single PR with
minimal code changes.

## PR Sequence

### PR 1: Metric Model V3 design documents (this PR)

**Branch**: `docs/metric-model-v3`

**Commits**:
1. `docs(design): add Metric Model V3 design document`
   - `docs/design/metric-model-v3.md` — all 8 decisions with spike citations
2. `docs(design): add V3 implementation roadmap`
   - `docs/design/v3-roadmap.md` — this file
3. `docs(design): update V2 doc with forward pointer to V3`
   - `docs/design/metric-model-v2.md` — append superseded-by section

**No code changes.** Docs-only PR.

### PR 2: Add schema_version field

**Branch**: `feat/schema-version`

**Commits**:
1. `feat(models): add schema_version field to AnalysisResult`
   - `src/vocal_analyzer/models/results.py`:
     - Add `schema_version: int = 2` field to `AnalysisResult`
     - Serialize in `to_dict()`: `result["schema_version"] = self.schema_version`
     - Deserialize in `from_dict()`: `schema_version=data.get("schema_version", 2)`
   - `src/vocal_analyzer/engine/analyzer.py`:
     - Set `schema_version=3` when constructing `AnalysisResult` in `analyze_sound()`

2. `test(models): add schema_version round-trip and compat tests`
   - `tests/test_models/test_results.py`:
     - Test V3 payload round-trips with `schema_version=3`
     - Test V2 payload (no `schema_version` key) deserializes as `schema_version=2`
     - Test unknown keys in payload are ignored (forward compat)

3. `chore(bench): bless baselines with schema_version field`
   - Run both benchmark suites
   - Bless `public-seed-v14` and `sustained-vowel-v13` with `schema_version` in payloads

**Estimated scope**: ~20 lines of production code, ~40 lines of tests.

### PR 3 (deferred): Remove spectral_tilt alias

**Not scheduled for V3.** Deferred to V4 or later.

**Prerequisites**:
- Confirm no active consumers read `spectral_tilt` from stored payloads
- One full version window (V3 → V4) for migration

**Commits** (when scheduled):
1. `feat(models): remove spectral_tilt legacy alias`
   - Remove `spectral_tilt` field from `AnalysisResult`
   - Remove backfill logic in `__post_init__()`
   - Remove from `to_dict()` and `from_dict()`
2. `test(models): update tests for spectral_tilt removal`
3. `feat(registry): remove spectral_tilt fallback from metric_registry`
4. `chore(bench): re-bless baselines without spectral_tilt`

## Benchmark Re-Bless Points

| PR | Re-bless? | Reason |
|----|-----------|--------|
| PR 1 (docs) | No | No code changes |
| PR 2 (schema_version) | Yes | New field in serialized output changes baseline JSON |
| PR 3 (spectral_tilt removal) | Yes | Removed field changes baseline JSON |

## Timeline Dependencies

```
PR 1 (docs) ──> PR 2 (schema_version)
                        │
                        ▼
              (V3 complete — ship)
                        │
                        ▼
              PR 3 (spectral_tilt — deferred to V4)
```

## Reopen Criteria for Rejected Extractors

Any future attempt to reintroduce FormantPath or PESTO must:

1. Start as a new evaluation spike on a separate branch.
2. Beat or match the current extractor on both benchmark suites without
   tolerance widening.
3. Stay within existing `METRIC_TOLERANCES` on persisted summary metrics —
   not just per-frame agreement.
4. Justify the dependency and runtime cost (PESTO's 331 MB torch dependency
   and 10x runtime penalty were disqualifying factors).
5. Land as a dedicated PR with reviewable drift summaries before any
   tolerance discussion begins.

For reference, the bar the rejected extractors missed:

- **FormantPath**: 62.3 Hz mean dispersion drift vs 40 Hz tolerance;
  31/50 public-seed entries exceeded dispersion tolerance alone.
- **PESTO**: 11.6 Hz mean median drift vs 5 Hz tolerance; 90 tolerance
  exceedances across 60 entries.

## Verification Checklist

For each PR:
- [ ] `uv run pytest -q` passes
- [ ] `uv run ruff check src tests benchmarks` passes
- [ ] Benchmark baselines blessed (when applicable)
- [ ] PR review via `/pr-review-toolkit:review-pr` with no outstanding findings
