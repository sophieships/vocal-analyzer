# Validation Boundary

Vocal Analyzer is a descriptive acoustic analysis tool. Its metrics are useful
for tracking pitch, resonance proxies, voice quality, and recording conditions
over time; they are not a validated perceptual prediction model.

## Evidence tiers

### Externally anchored

- Pitch has a gold-standard acoustic anchor through PTDB-TUG: selected
  microphone recordings across female and male speaker partitions are compared
  with paired laryngograph-derived REF F0 tracks. The checks include
  REF-derived summary F0 values and frame-level voiced/unvoiced, gross-error,
  fine-error, octave-error, and missing-rate metrics. This checks pitch
  extraction against an external acoustic reference; it is not perceptual
  validation.
- Formants have a first v0.3 gold-standard acoustic anchor through SpAA-LAB
  Vowels: licensed sustained-vowel recordings carry review-pinned
  whole-recording F1/F2/F3 medians for drift review. These are reproducibility
  anchors derived from a reviewed acoustic benchmark run, not independent
  published formant measurements. This is additive to the sustained-vowel
  continuity baseline and is not perception, gender-classification, or clinical
  validation.
- Project-generated Praat KlattGrid vowels add v0.5 synthetic formant
  expected-value checks across low/mid/high F0 bands and male-like/female-like
  formant-interval stressors. These check the acoustic extraction pipeline
  against known resonances; they are not natural-speech or perceptual
  validation.
- The sustained-vowel suite is an acoustic continuity anchor for formant
  behavior, not a listener-outcome claim.

### Continuity-tested

- Whole-recording pitch, formants, HNR, voice-quality fields, sibilants, and
  derived controls are compared against blessed benchmark baselines.
- Recording-stressor controls carry expected warning reason contracts, so
  validation reports flag missing or unexpected low-SNR, clipping,
  low-sample-rate, and high-F0 risk cues.
- The `public-seed:robustness` subset runs clean source rows plus deterministic
  synthetic stressors for noise, clipping, sample-rate, codec/transcode,
  duration/short-clip, room-response, channel-layout, and high-F0/source-filter
  risk. Validation reports aggregate warning recall/precision, metric missing
  rates, confidence downgrades, and control-minus-clean bias/drift by stressor
  family and severity. This is evidence about constructed transforms in the
  checked rows, not universal device, microphone, room, codec, accent, or
  population robustness.
- Project-generated seeded-noise KlattGrid voice-quality rows check that CPPS
  and HNR move in the expected direction from clean to breathy/rough acoustic
  variants. Validation reports aggregate CPPS, HNR, residual H1*, corrected/raw
  H1-H2, H1-A3, alpha ratio, Hammarberg index, spectral slope, local
  jitter/shimmer, evidence tiers, confidence counts, warning counts, and
  missing rates for those rows. These are seeded-noise smoke checks, not
  perceptual, pathology, diagnostic, or clinical validation.
- Local jitter and shimmer are carried as descriptive perturbation fields in
  the voice-quality payload. They are continuity-tested in benchmark baselines
  and offline comparator plumbing, but they are not yet externally anchored.
- A lightweight offline comparator harness can read frozen CSV exports for
  selected voice-quality metrics, including future VoiceSauce/openSMILE-style
  exports. The current committed fixture exercises CPPS, local jitter, and
  local shimmer agreement plumbing on project-generated synthetic rows only,
  using analyzer-captured seed values to test the parser and mapping path. It
  reports analyzer-minus-comparator agreement with bias, MAE, RMSE, max
  absolute error, pass/fail counts, unchecked counts, and missing rates. It
  does not add MATLAB/openSMILE runtime dependencies, does not make local
  jitter/shimmer externally anchored, and does not constitute natural-speech or
  perceptual validation.
- PVQD v4 now has an opt-in `pvqd-pilot` suite with three connected-speech
  WAV files downloaded from Mendeley Data on demand and verified against
  file-level SHA256/size metadata. It adds licensed natural-speech coverage
  for descriptive voice-quality/timbre behavior only; it is not perceptual,
  listener, diagnostic, pathology, clinical, or outcome validation, and it is
  not yet registry-pinned as a baseline.
- `public-seed` remains the whole-recording continuity baseline for history,
  comparisons, and regression wrappers.

### Descriptive only

- F0 / spectral-tilt coherence and distribution summaries are contextual
  acoustic cues, not validated gender-perception predictors.
- Local jitter, local shimmer, alpha ratio, Hammarberg index, and spectral
  slope are descriptive timbre/perturbation cues unless a future comparator
  lane explicitly anchors them.

### Experimental

- Speaker similarity is a user-enrolled tracking cue, not speaker verification.
  It is surfaced as experimental because it depends on an optional neural
  embedding model and a user-provided reference, not on the acoustic benchmark
  lanes that anchor pitch and formants.

## Runtime evidence status

The API and dashboard surface these tiers per metric in completed analysis
payloads as `evidence_status`. This is separate from per-recording
`metric_evidence` confidence: confidence describes whether a measurement in
this recording is degraded, while evidence status describes what kind of
benchmark or documentation support the metric has. Both remain acoustic-only
labels and do not claim perceptual, listener, gender-classification, or
clinical validation.

## Tolerance policy

Continuity suites use the module-global tolerances in
`benchmarks/tolerances.py`. Gold-standard rows can also carry
`metadata.expected_values`; comparison emits `gold_standard_deviation` findings
when a measured value exceeds the applicable tolerance around that external
reference. Gold-standard suites may override tolerance values in their
manifest when an external acoustic reference is less repeatable than ordinary
same-pipeline baseline drift; those manifest overrides apply to both external
reference deviations and any later same-suite baseline comparisons.

## Baseline provenance

Committed baseline bundles must be reviewable back to a clean benchmark run.
`benchmarks.compare bless` rejects missing git provenance and dirty run
metadata for public, sustained-vowel, and gold-standard lanes. Dirty metadata
is allowed only through the explicit `--allow-dirty-private-local` escape hatch
for the local-only `private-local` lane; private manifests, audio, and
baselines remain outside commits.

## Validation reports

Benchmark validation reports repeat the acoustic-only boundary in both JSON and
Markdown. They include machine-readable non-claims, evidence-scope text, and
expected-value aggregate statistics such as bias, MAE, median absolute error,
RMSE, max absolute error, missing counts, and pass/fail counts. These
aggregates describe the current benchmark rows only. Stressor sections use
agreement, bias/drift, missing-rate, warning-behavior, confidence-downgrade,
and stability signals rather than correlation alone; they are not population
accuracy, perceptual, listener-outcome, device-fairness, pathology,
diagnostic, clinical, or outcome validation.
