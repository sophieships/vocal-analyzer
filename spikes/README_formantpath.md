# FormantPath Evaluation Spike

## Purpose

Evaluate whether Praat's FormantPath (Weenink 2023, ICPhS) produces better
formant tracks than the current Escudero-style corridor search used in
vocal-analyzer. FormantPath also eliminates sex-based ceiling heuristics,
which is an inclusivity benefit for a tool serving trans and non-binary users.

## Methods Compared

### Corridor Search (current production)

- Tests 9 linearly-spaced Burg ceilings: 4500-6500 Hz in 250 Hz steps
- Each ceiling produces a separate `to_formant_burg()` analysis
- Picks the ceiling with the lowest frame-to-frame F1-F3 roughness cost
- Roughness = sum of squared frame-to-frame differences + NaN penalty (1e6)
- Falls back to pitch-based heuristic if corridor fails

### FormantPath (Weenink 2023)

- `praat.call(sound, "To FormantPath (burg)", ...)` with parameters:
  - time_step: 0.005 s
  - max_n_formants: 5
  - middle_ceiling: 5500.0 Hz
  - window_length: 0.025 s
  - pre_emphasis_from: 50.0 Hz
  - ceiling_step_size: 0.05 (log scale)
  - n_steps_up_down: 4 (9 total analyses)
- Selects the optimal ceiling per-frame using dynamic programming
  (transition + local costs), rather than a single global ceiling
- Extracts the optimal Formant via `praat.call(fp, "Extract Formant")`

## Comparison Methodology

1. Both methods evaluated on identical voiced timepoints from `extract_pitch()`
2. F1-F4 medians computed at those timepoints
3. Formant dispersion (Reby & McComb 2003 regression) and VTL (Fitch 1997)
   derived from medians using existing production helpers
4. Roughness scored using the same `_score_formant_track()` function
5. Wall-clock timing for extraction only (excludes audio loading and pitch)

## Tolerance Thresholds

From `benchmarks/tolerances.py` — drift exceeding these suggests the methods
produce meaningfully different results:

| Metric | Absolute | Relative |
|--------|----------|----------|
| F1 median | 80 Hz | 3% |
| F2 median | 120 Hz | 3% |
| F3 median | 150 Hz | 3% |
| F4 median | 180 Hz | 4% |
| Dispersion | 40 Hz | 3% |
| VTL | 0.4 cm | 3% |

## How to Run

```
uv run python spikes/formantpath_eval.py --suite all --output-dir spikes/
```

Options:
- `--suite public-seed|sustained-vowel|all` (default: all)
- `--output-dir PATH` (default: spikes/)

## How to Interpret Results

- **formantpath_results.json**: Per-entry and summary data. Check
  `within_tolerance` flags for entries where methods diverge beyond thresholds.
- **formantpath_summary.md**: Human-readable overview with go/no-go guidance.

### Decision criteria

- **Go**: FormantPath stays within tolerance on all/most entries and is
  smoother (lower roughness) on a majority. Safe to migrate with a baseline
  re-bless.
- **No-go**: Drift materially exceeds tolerances on many entries, or
  FormantPath failure rate increases. Migration would require tolerance
  recalibration.
- **Needs review**: Mixed results — FormantPath smoother on some entries
  but drifts on others. Investigate whether the drift is concentrated in
  edge cases (short audio, noisy, few voiced frames).

## References

- Weenink, D. (2023). FormantPath. Proceedings of ICPhS.
- Escudero, P., Boersma, P., Rauber, A. S., & Bion, R. A. H. (2009).
  A cross-dialect acoustic description of vowels. *JASA*
- Galvano, A. (2025). UC Berkeley D-Lab: Using FormantPath in Parselmouth.
