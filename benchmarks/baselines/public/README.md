# Public Benchmark Baselines

The public benchmark suite now supports two formant analysis tracks:

- `whole_recording`: the historical voiced-frame median analysis used for
  continuity, history, and the existing `public-seed-v1` baseline
- `per_vowel`: the segmented vowel analysis that produces a separate
  stability-weighted aggregate

## Baseline Strategy

- `public-seed-v1` remains the whole-recording continuity baseline.
- `sustained-vowel-v1` is the public sustained-vowel anchor baseline.
- `public-seed-v3` / `sustained-vowel-v3` use two-pass adaptive pitch
  extraction (De Looze & Hirst 2008). Pitch range, variability, and
  min/max values shift for some speakers because octave errors and
  tracking artifacts are reduced by the narrower search range.
- Benchmark classifications track `pitch` and `formant_dispersion`.
- Structured `voice_quality` and legacy `spectral_tilt` remain in benchmark
  payloads as descriptive continuity fields.
- Per-vowel metrics are carried in benchmark artifacts under
  `result.formants.per_vowel.aggregate.*`.
- Stability comparisons ignore raw segment timing detail but retain the
  per-vowel aggregate metrics.
- Raw whole-recording F1/F2/F3 values and HNR remain committed for continuity,
  anchor checks, and descriptive comparison only.
- Any future per-vowel-only public baseline should be added as a separate
  version rather than replacing `public-seed-v1`.

This keeps historical comparisons stable while allowing the segmented
analysis to develop its own regression contract.

## Source Provenance

- CMU ARCTIC now downloads from an HTTPS SourceForge mirror instead of the
  legacy `festvox.org` HTTP endpoints. The existing SHA-256 pins remain the
  byte-identity check for those archives.
- Hugging Face rows-backed clips now write a sibling
  `*.wav.provenance.json` file alongside each downloaded raw clip. Those
  sidecars record the stable rows identity (`dataset`, `config`, `split`,
  `offset`, `row_idx`, `row_id`) plus the fetched audio URL, response
  metadata, and a SHA-256 digest of the downloaded bytes.
