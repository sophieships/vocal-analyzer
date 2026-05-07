# Baseline delta: `gold-standard-v0` -> `gold-standard-v0.2-pitch-anchor`

## Scope

- Adds the first gold-standard acoustic pitch anchor for v0.2.
- Corpus: PTDB-TUG, sourced through the official per-file HTTP tree.
- Rows: `ptdb-tug-f01-si455`, `ptdb-tug-m01-sx8`.
- Expected values: REF `.f0` positive-frame `pitch.mean` and `pitch.median`.
- Descriptive provenance: REF voiced fraction remains recorded on the
  `reference_source` object, but it is not treated as a gold-standard analyzer
  expectation.
- Tolerances: manifest-level acoustic-reference tolerances are wider than
  same-pipeline continuity drift tolerances, so first-run findings distinguish
  external reference deviation from ordinary baseline movement.

## Baseline Status

No registry-pinned `gold-standard` baseline is blessed in this change. The
manifest is intentionally ready for a later reviewable blessing run; until
then, the external-reference check is exercised by focused tests and by local
`benchmarks.run --suite gold-standard` runs. A future blessed baseline will let
`benchmarks.compare against-baseline` report these deviations in normal
reviewable artifacts.

## Boundary

This delta adds an acoustic pitch-reference comparison only. It does not claim
listener, gender-perception, clinical, or other perceptual validation.
