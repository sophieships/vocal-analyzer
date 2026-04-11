# PESTO Pitch Evaluation Spike

## Purpose

Evaluate whether PESTO v2 (a neural pitch tracker) produces comparable or
better pitch extraction results than the current Praat AC + De Looze-Hirst
adaptive bounds approach, and quantify the dependency cost.

## Methods Compared

### Praat AC (current production)

- Two-pass adaptive pitch bounds (De Looze & Hirst 2008):
  - Pass 1: wide range (60-700 Hz) with `to_pitch_ac(very_accurate=True)`
  - Compute Q1/Q3, narrow to 0.75*Q1 .. 1.5*Q3
- Returns: mean, median, min, max, std_dev, range, percentage_voiced,
  std_dev_semitones, min_p5_hz

### PESTO v2 (Riou et al. 2023/2025)

- ~130k parameters, self-supervised, 12x real-time on CPU
- `pesto.predict(audio_tensor, sr, step_size=10.0)` returns per-frame
  F0 estimates with confidence scores
- Summary statistics derived from voiced frames (confidence >= threshold)
- Uses `_std_dev_semitones()` from existing pitch.py for consistent
  semitone variability computation

## Confidence Threshold Selection

The spike evaluates three thresholds: **0.3**, **0.5**, **0.7**.

Threshold selection is **run-level** (not per-entry) to avoid overfitting.
The threshold with the fewest tolerance exceedances across all entries is
selected, with ties broken by mean voicing rate drift.

## Comparison Methodology

1. Both methods run on identical normalized audio (mono 44.1 kHz WAV)
2. Summary statistics derived from voiced frames for both
3. Per-metric drift computed against Praat as baseline
4. Tolerance checks from `benchmarks/tolerances.py`
5. Per-frame agreement: nearest-neighbor timestamp alignment, % within
   1 semitone on mutually-voiced frames
6. Wall-clock timing excludes audio loading (PESTO warm-up call before
   timed loop to avoid cold-start skew)

## Tolerance Thresholds

From `benchmarks/tolerances.py`:

| Metric | Absolute | Relative |
|--------|----------|----------|
| pitch.mean | 5.0 Hz | 1% |
| pitch.median | 5.0 Hz | 1% |
| pitch.min | 8.0 Hz | 3% |
| pitch.max | 8.0 Hz | 3% |
| pitch.std_dev | 5.0 Hz | 5% |
| pitch.std_dev_semitones | 0.5 | 10% |
| pitch.range | 8.0 Hz | 5% |
| pitch.percentage_voiced | 0.05 | 3% |

## Dependency Footprint

Adding PESTO brings substantial transitive dependencies:

- **pesto-pitch**: ~130k parameter model, small package
- **torch**: The main cost — typically 200-800 MB depending on platform
- **torchaudio**: Required by pesto-pitch

The spike includes an automated dependency analysis section that measures
installed sizes. The decision to add PESTO must weigh accuracy gains
against this dependency footprint.

### Alternatives to torch

- **onnxruntime**: Convert PESTO model to ONNX format, ~30 MB dependency.
  Not yet available as a packaged option for pesto-pitch.
- **Optional extras**: `[neural-pitch]` extra group — users opt in explicitly,
  keeping the default install lightweight.

## How to Run

```
uv add --dev pesto-pitch  # if not already installed
uv run python spikes/pesto_eval.py --suite all --output-dir spikes/
```

## Decision Criteria

- **Swap candidate**: Zero or near-zero tolerance exceedances, >90%
  per-frame agreement, acceptable dependency cost.
- **Opt-in candidate**: Low exceedances, good agreement, but dependency
  cost warrants `--pitch-tracker=neural` opt-in flag rather than default.
- **Reject for now**: Many tolerance exceedances or low agreement.
  Wait for onnxruntime path or improved model.

## References

- Riou, A., et al. (2023/2025). PESTO: Pitch estimation with
  self-supervised transposition-equivariant objective. ISMIR.
- De Looze, C., & Hirst, D. J. (2008). Detecting changes in key and
  range for the automatic modelling and coding of intonation.
