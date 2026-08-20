# Public Benchmark Baselines

The public benchmark suite supports two formant analysis tracks:

- `whole_recording`: the voiced-frame median analysis used for continuity,
  history, and the registry-pinned public-seed baseline
- `per_vowel`: the segmented vowel analysis that produces a separate
  stability-weighted aggregate

## Baseline Strategy

- `benchmarks/baselines/registry.json` is the authority on which bundle each
  suite compares against; older bundles in this directory are the provenance
  chain behind that pin, with the per-blessing notes in
  `benchmarks/baselines/deltas/`.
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
  version rather than replacing the registry-pinned whole-recording baseline.

This keeps historical comparisons stable while allowing the segmented
analysis to develop its own regression contract.

## Source Provenance

- CMU ARCTIC downloads from the HTTPS SourceForge mirror
  (`CMU_ARCTIC_TLS_MIRROR` in `benchmarks/manifest_public.py`). The committed
  SHA-256 pins are the byte-identity check for those archives.
- Hugging Face rows-backed clips write a sibling
  `*.wav.provenance.json` file alongside each downloaded raw clip. Those
  sidecars record the stable rows identity (`dataset`, `config`, `split`,
  `offset`, `row_idx`, `row_id`) plus the fetched audio URL, response
  metadata, and a SHA-256 digest of the downloaded bytes.
