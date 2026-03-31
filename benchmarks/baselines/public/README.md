# Public Benchmark Baselines

The public benchmark suite now supports two formant analysis tracks:

- `whole_recording`: the historical voiced-frame median analysis used for
  continuity, history, and the existing `public-seed-v1` baseline
- `per_vowel`: the segmented vowel analysis that produces a separate
  stability-weighted aggregate

## Baseline Strategy

- `public-seed-v1` remains the whole-recording continuity baseline.
- Per-vowel metrics are carried in benchmark artifacts under
  `result.formants.per_vowel.aggregate.*`.
- Stability comparisons ignore raw segment timing detail but retain the
  per-vowel aggregate metrics.
- A future blessed per-vowel baseline should be added as a separate version
  rather than replacing `public-seed-v1`.

This keeps historical comparisons stable while allowing the segmented
analysis to develop its own regression contract.
