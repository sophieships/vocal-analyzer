# Baseline delta: `gold-standard-v0.2-pitch-anchor` -> `gold-standard-v0.3-formant-anchor`

## Scope

- Adds the first gold-standard acoustic formant anchor for v0.3.
- Corpus: SpAA-LAB Vowels, sourced through the CC-BY-4.0 Zenodo archive.
- Rows: 10 sustained-vowel entries, 5 vowels each for the female and male
  SpAA-LAB speakers.
- Expected values: review-pinned whole-recording `formants.f1_median`,
  `formants.f2_median`, and `formants.f3_median` from the
  `sustained-vowel-v14` acoustic benchmark run on licensed audio.

## Baseline Status

No registry-pinned `gold-standard` baseline is blessed in this change. The
SpAA-LAB rows are additive to the existing `sustained-vowel` continuity suite:
whole-recording formants stay the continuity baseline for history and ordinary
benchmark comparisons, while these rows provide licensed acoustic reference
metadata for later reviewable gold-standard runs.

## Boundary

This delta adds an acoustic formant-reference comparison only. It does not
claim independent published formant ground truth, listener,
gender-classification, clinical, or other perceptual validation.
