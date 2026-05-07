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

`gold-standard-v0.3-formant-anchor` is now the registry-pinned
`gold-standard` baseline. It was blessed from a clean `main` run at
`ddca23fd800fe6794604e3be71626a53f6fac00b` after a clean comparison and
validation report:

- Run artifact: `benchmarks/.artifacts/runs/20260507T181321Z-ddca23f`
- Result rows: 12
- Run failures: 0
- Comparison failures: 0
- Comparison warnings: 0
- Expected-value deviations: 0

## Boundary

This delta adds an acoustic formant-reference comparison only. It does not
claim independent published formant ground truth, listener,
gender-classification, clinical, or other perceptual validation.
