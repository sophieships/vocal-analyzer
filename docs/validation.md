# Validation Boundary

Vocal Analyzer is a descriptive acoustic analysis tool. Its metrics are useful
for tracking pitch, resonance proxies, voice quality, and recording conditions
over time. The one runtime perceptual model today is the PVQD CAPE-V
voice-quality readout, validated only against published PVQD
severity/roughness/breathiness/strain ratings with held-out MAE uncertainty. It
is not a perceived-gender, clinical, diagnosis, or treatment outcome model.

## Evidence tiers

Metric-key tables are checked against `summaries/evidence_tiers.py` in CI.
Evidence reflects the documented corpus scope, never tolerance membership.

### Externally anchored

| Metric key | Evidence tier |
| --- | --- |
| `f0` | externally anchored |
| `f1_median` | externally anchored |
| `f2_median` | externally anchored |
| `f3_median` | externally anchored |
| `jitter_local` | externally anchored |
| `shimmer_local` | externally anchored |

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
- Local jitter and local shimmer have an external acoustic agreement anchor
  for the gold-standard synthetic voice-quality rows via a frozen openSMILE
  eGeMAPSv02 offline export. The comparator records openSMILE jitterLocal
  and shimmerLocaldB values converted into Vocal Analyzer percent units and
  reports analyzer-minus-comparator deltas. This is a reproducible cross-tool
  perturbation check, not perceptual, pathology, diagnostic, or clinical
  validation.
- The sustained-vowel suite is an acoustic continuity anchor for formant
  behavior, not a listener-outcome claim.

### Externally validated perception

| Metric key | Evidence tier |
| --- | --- |
| `voice_quality_perception` | externally validated perception |

- PVQD v4 supplies published human CAPE-V and GRBAS ratings for 296
  connected-speech files under CC-BY-4.0. The `pvqd-pilot` benchmark suite is
  promoted to that full rated cohort using a committed metadata manifest of
  Mendeley file IDs, SHA256 hashes, sizes, source DOI/version, and rating-file
  aliases; raw WAVs remain download-on-demand. The `pvqd-perception-v1` model
  predicts CAPE-V severity, roughness, breathiness, and strain from the
  analyzer's deterministic acoustic feature vector, with grouped held-out
  validation and runtime uncertainty. The evidence tier means external
  published human ratings with PVQD-internal speaker-grouped held-out/CV
  scoring, not cross-corpus validation on a second voice-quality dataset. This
  is voice-quality perception only: not perceived gender, diagnosis, pathology
  screening, clinical, or outcome validation.

### Continuity-tested

| Metric key | Evidence tier |
| --- | --- |
| `cpps_db` | continuity-tested |
| `f4_median` | continuity-tested |
| `formant_ceiling_hz` | continuity-tested |
| `formant_dispersion` | continuity-tested |
| `hnr_db` | continuity-tested |
| `intensity` | continuity-tested |
| `per_vowel_formants` | continuity-tested |
| `percentage_voiced` | continuity-tested |
| `pitch_expressiveness` | continuity-tested |
| `pitch_range` | continuity-tested |
| `sibilant_cog` | continuity-tested |
| `sibilant_kurtosis` | continuity-tested |
| `sibilant_skewness` | continuity-tested |
| `sibilant_spread` | continuity-tested |
| `voice_quality` | continuity-tested |
| `vtl_cm` | continuity-tested |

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
  variants. Validation reports aggregate CPPS, HNR, historical residual H1*, corrected/raw
  H1-H2, H1-A3, alpha ratio, Hammarberg index, spectral slope, local
  jitter/shimmer, evidence tiers, confidence counts, warning counts, and
  missing rates for those rows. These are seeded-noise smoke checks, not
  perceptual, pathology, diagnostic, or clinical validation.
- A lightweight offline comparator harness can read frozen CSV exports for
  selected voice-quality metrics. The current committed fixtures layer a real
  openSMILE eGeMAPSv02 export for local jitter/shimmer over the older
  analyzer-captured CPPS continuity row. Reports include analyzer-minus-
  comparator agreement with bias, MAE, RMSE, max absolute error, pass/fail
  counts, unchecked counts, and missing rates. The default benchmark harness
  still has no MATLAB/openSMILE runtime dependency, CPPS is not externally
  anchored yet, and these rows do not constitute natural-speech or perceptual
  validation.
- PVQD v4 natural-speech acoustic drift is tracked through the same
  download-on-demand `pvqd-pilot` suite used by the perception model. The
  acoustic benchmark rows remain continuity checks; the perceptual claim lives
  only in the blessed `pvqd-perception-v1` model artifact and its held-out
  validation report.
- `public-seed` remains the whole-recording continuity baseline for history,
  comparisons, and regression wrappers.

### Descriptive only

| Metric key | Evidence tier |
| --- | --- |
| `alpha_ratio` | descriptive only |
| `duration_seconds` | descriptive only |
| `f0_distribution` | descriptive only |
| `f0_tilt_coherence` | descriptive only |
| `hammarberg_index` | descriptive only |
| `num_voiced_frames` | descriptive only |
| `per_vowel_coverage` | descriptive only |
| `pitch_dynamism_quotient` | descriptive only |
| `sample_rate` | descriptive only |
| `spectral_slope` | descriptive only |

- F0 / spectral-tilt coherence and distribution summaries are contextual
  acoustic cues, not validated gender-perception predictors.
- Alpha ratio, Hammarberg index, and spectral slope are descriptive
  timbre cues unless a future comparator lane explicitly anchors them.
### Experimental

| Metric key | Evidence tier |
| --- | --- |
| `residual_h1_db` | experimental |
| `speaker_similarity` | experimental |

- Residual H1 is an experimental descriptive cue; a drift tolerance does not
  establish external validity.
- Speaker similarity is a user-enrolled tracking cue, not speaker verification.
  It is surfaced as experimental because it depends on an optional neural
  embedding model and a user-provided reference, not on the acoustic benchmark
  lanes that anchor pitch and formants.

## Runtime evidence status

The API and dashboard surface these tiers per metric in completed analysis
payloads as `evidence_status`. This is separate from per-recording
`metric_evidence` confidence: confidence describes whether a measurement in
this recording is degraded, while evidence status describes what kind of
benchmark or documentation support the metric has. All tiers remain
acoustic-only except the explicit `externally validated perception` PVQD
voice-quality tier. No tier claims perceived-gender, listener-outcome,
speaker-identity, diagnostic, clinical, or treatment-outcome validation.

## Tolerance policy

Continuity suites use the module-global tolerances in
`benchmarks/tolerances.py`. Gold-standard rows can also carry
`metadata.expected_values`; comparison emits `gold_standard_deviation` findings
when a measured value exceeds the applicable tolerance around that external
reference. Gold-standard suites may override tolerance values in their
manifest when an external acoustic reference is less repeatable than ordinary
same-pipeline baseline drift; those manifest overrides apply to both external
reference deviations and any later same-suite baseline comparisons. The
`pvqd-pilot` natural-speech acoustic baseline currently uses the global
tolerances unchanged. The PVQD perception model has separate file-count and
held-out MAE gates before a runtime artifact can be blessed.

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


### Harmonic correction revision (issues #526–528)

The corrected H1–H2 and H1–A3 methods now use the DC-normalized digital
conjugate-pole response in Iseli, Shue & Alwan (2007), Eq. 1
([primary paper](https://www.seas.ucla.edu/spapl/paper/Iseli_JASA_07.pdf),
DOI 10.1121/1.2697522), evaluated at the 16 kHz preprocessing target rate for
every recording because the response is sample-rate dependent. Numerical
tests compare against an independently evaluated polynomial transfer function
at 16, 22.05, 44.1 and 48 kHz, including narrow/wide bandwidths and harmonics
on/off the resonance. These validate the correction mathematics, not the
accuracy of estimated formants or the clinical interpretation of the metric.

Residual H1* is retired (option 3 of #527). We do not have validated fixed
population regression coefficients, and analysis does not receive speaker
history. A within-recording OLS fit with an intercept removes every constant
H1* level shift: the residual mean is zero by construction, while its median
need not be zero but is equally level-insensitive. Tests pin that distinction
and verify that new results emit no residual for any level shift. This is
not an implementation of Chai & Garellek's population-reference measure.
The nullable historical schema remains readable; no new population measure
or substitute coefficients are claimed.

The retained experimental frame helper accepts aligned reliable pitch
candidates, skips zero/nonfinite F0, and scales its window/search radius to
each frame. It reads formant frequencies/bandwidths at that frame time when
a track is supplied, skips unavailable track measurements, and uses median
pairs only when no track exists. Each accepted frame records its F0, time
and `frame`/`median` source. Glide and steady-tone tests cover that contract.
It no longer feeds a production residual summary. Whole-recording harmonic
differences keep their existing aggregation policy.

The committed PVQD v1 ridge artifact was trained on the former correction
and residual semantics; its validation does not transfer to these methods.
It must not produce predictions on method-v2 inputs until a new model has
passed corpus evaluation. No baseline or model is blanket re-blessed.

### Formant ceiling search baseline (issues #452, #476, #484, #487)

Production analysis searches for the formant ceiling per recording
(`optimize_formant_ceiling`, the corridor); the benchmark suites pin the
ceiling so their baselines measure only extraction drift. The corridor-on leg
of the sustained-vowel suite runs the search and compares against its own
baseline, `sustained-vowel-corridor-on-v1` (registry key
`sustained-vowel:corridor-on`). Its first bless followed the #484 fix, which
stopped the search choosing a ceiling at which the tracker loses F2 (#476:
male /u/ read F2 2641 Hz at a 6500 Hz ceiling, 800 Hz after the fix).

Evidence recorded for the bless, all at the merge of #484:

- Sustained vowels, corridor on: one of ten entries changed (`spaa-male-u`),
  and the harness invariant that /e/ keeps a higher F2 than /u/ went from
  failing to passing for both speakers.
- KlattGrid synthetic anchors, gold-standard corridor on: summed
  |F1| + |F2| + |F3| error 594.9 Hz before and after, with all twelve anchors
  within the gold-standard tolerances. These anchors are project-generated
  vowels with exact synthesis targets; they check extraction against known
  resonances and are not natural-speech or perceptual validation.
- `benchmarks/corridor_survey.py` over the 66 WAVs PR #448 used: the chosen
  ceiling changed on 2 of 66 entries (both `spaa-male-u` recordings).
- Corridor-off legs (`make bench-gold`, `make bench-robustness`, sustained
  vowels) compared against their existing baselines with no failures;
  `bench-gold` kept its two shimmer warnings, which do not depend on formants.
  Those baselines were not re-blessed.

`benchmarks/baselines/deltas/sustained-vowel-corridor-on-v1-bless.md` has the
per-entry tables. Corridor-on formants carry method versions
`formants.formant_dispersion_hz` and `formants.vtl_cm` `"2"` and
`formants.f1_median` to `f3_median` `"3"`, so results from before the fix are
marked as a method change rather than compared as continuous.
