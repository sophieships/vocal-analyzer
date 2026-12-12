# Validation boundary

Vocal Analyzer is a descriptive acoustic analysis tool for tracking pitch, resonance proxies,
voice quality, and recording conditions over time.

**Scope boundary:** All evidence tiers below are acoustic-only except the
`externally validated perception` tier for the PVQD CAPE-V voice-quality model (validated only
against published PVQD severity, roughness, breathiness, and strain ratings with held-out MAE
uncertainty). No metric or tier claims perceived-gender correlation, listener-outcome
prediction, speaker verification, clinical diagnosis, or voice-pathology screening. See
[Known limits](#known-limits).

## Evidence tiers

The metric-key tables list the tiers recorded in `summaries/evidence_tiers.py`; CI checks that
registry against the generated benchmark reports, and keeping these tables in step with it is a
manual step.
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
  fine-error, octave-error, and missing-rate metrics.
- The PTDB-TUG expansion study scores 400 rows from all 20 speakers and
  screens the REF track against a second F0 estimate from the raw EGG
  (`benchmarks/PTDB_EXPANSION.md`). Screening masks 0.26 % of REF-voiced
  frames; gross pitch error is 2.6 % unscreened and 2.4 % screened, highest
  below 180 Hz, and concentrated in three of the ten women. PTDB-TUG has
  1,778 REF frames from 9 speakers at 250 Hz and above, too few to support
  a high-pitch accuracy claim by itself.
- Pitch also has two known-contour references. `world-resynth` resynthesizes
  free-license speech and sustained vowels with WORLD under authored F0
  contours (flat, glides, voicing gaps, note steps, vibrato), so the imposed F0
  is exact on natural spectral envelopes, with vocoder artifacts. `vocadito`
  scores 40 unaccompanied singing excerpts against musician-corrected F0. Both
  use the PTDB-TUG frame metrics; details in `benchmarks/PITCH_REFERENCES.md`.
- Pitch has an instrumental anchor on the CMU ARCTIC bdl, jmk and slt
  speakers: the 0.95 release recordings are scored against an F0 track derived
  from the electroglottograph channel of the 32 kHz originals, with frames
  masked where the two EGG estimates disagree. The eight public-seed
  continuity rows from bdl and slt are among the scored utterances, so those
  recordings now have a reference without changing their audio; the
  public-seed rows from clb and rms have none.
- Pitch on high and gliding voices has an EGG anchor in the Saarbrücken Voice
  Database (`svd-egg`, exploratory, no baseline): 919 /a i u/ rows at high
  pitch and as low-high-low glides from 233 healthy speakers sampled by sex
  and age band (at most 50 per cell, so the cells differ in size), scored
  against an F0 track derived from the paired EGG channel. One run on 8 Nov
  2026: octave errors on 0.31% of the high-vowel frames both tracks voiced
  (95% interval 0.04 to 0.67%; women 0.14%, men 0.47%) and 0.63% of those
  glide frames. Details in `benchmarks/validation/SVD_EGG.md`.
- The [Hillenbrand 1995 report](../benchmarks/validation/HILLENBRAND.md) is a
  research-local natural-speech formant comparison. It compares saved F1–F4
  medians with human-edited steady-state references on 1,668 /hVd/ tokens from
  men, women and children. It compares aligned F1–F3 on a judge-timed window and
  samples the Burg track at 20%, 50% and 80% of the vowel interval. The suite
  reports errors and missingness for isolated English vowels, including high-F0
  tokens.
- Ceiling-selection changes are judged by `make bench-ceiling-scorecard` (BENCHMARKS.md).
- SpAA-LAB Vowels supplies v0.3 gold-standard continuity checks. Review-pinned
  whole-recording F1–F3 medians on licensed sustained vowels check reproducibility
  alongside the sustained-vowel baseline.
- Project-generated Praat KlattGrid vowels add v0.5 synthetic formant
  expected-value checks across low/mid/high F0 bands and male-like/female-like
  formant-interval stressors, testing acoustic extraction against known
  synthetic resonances.
- Local jitter and local shimmer have an external acoustic agreement anchor
  for the gold-standard synthetic voice-quality rows via a frozen openSMILE
  eGeMAPSv02 offline export. The comparator records openSMILE `jitterLocal`
  and `shimmerLocaldB` values converted into Vocal Analyzer percent units and
  reports analyzer-minus-comparator deltas.
- The sustained-vowel suite serves as an acoustic continuity anchor for formant
  behavior.

### Externally validated perception

| Metric key | Evidence tier |
| --- | --- |
| `voice_quality_perception` | externally validated perception |

- PVQD v4 supplies published human CAPE-V and GRBAS ratings for 296
  connected-speech files under CC-BY-4.0. The `pvqd-pilot` benchmark suite is
  promoted to that full rated cohort using a committed metadata manifest of
  Mendeley file IDs, SHA256 hashes, sizes, source DOI/version, and rating-file
  aliases; raw WAVs remain download-on-demand. The `pvqd-perception-v3` model
  predicts CAPE-V severity, roughness, breathiness, and strain from the
  analyzer's deterministic acoustic feature vector, with grouped held-out
  validation and runtime uncertainty. This tier reflects PVQD-internal
  speaker-grouped held-out and cross-validated scoring against published human
  voice-quality ratings, not cross-corpus validation on a second dataset.
  Saved analyses using Rust pitch return `incompatible_model` for
  `pvqd-perception-v3`. CAPE-V predictions for these analyses await the
  pure-Rust v4 model.
  Predictions for recordings measured with the reduced-order formant retry or
  with F4 from the four-formant refit carry the `experimental` tier
  (see [Method changes that affect evidence](validation-method-changes.md)).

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
- Apparent tract length represents an idealized tube with the measured formant
  spacing. Whole-recording comparisons use the same dispersion-to-centimeter
  conversion on both sides. The continuity checks cover that acoustic estimate.
- In L2-ARCTIC, the mean native-minus-16 kHz /s/ center of gravity was −186 Hz.
  The report gives /ʃ/ separately. [Sibilant diagnostic](../benchmarks/validation/L2_ARCTIC.md)
- Recording-stressor controls carry expected warning reason contracts, so
  validation reports flag missing or unexpected low-SNR, clipping,
  low-sample-rate, and high-F0 risk cues.
- The `public-seed:robustness` subset runs clean source rows plus deterministic
  synthetic stressors for noise, clipping, sample-rate, codec/transcode,
  duration/short-clip, room-response, channel-layout, and high-F0/source-filter
  risk. Validation reports aggregate warning recall/precision, metric missing
  rates, confidence downgrades, and control-minus-clean bias/drift by stressor
  family and severity. These checks cover the constructed transforms only.
- Project-generated seeded-noise KlattGrid voice-quality rows verify that CPPS
  and HNR move in the expected direction from clean to breathy/rough acoustic
  variants, reporting aggregate CPPS, HNR, corrected/raw H1-H2, H1-A3, alpha
  ratio, Hammarberg index, spectral slope, local jitter/shimmer, evidence
  tiers, confidence counts, warning counts, and missing rates.
- A lightweight offline comparator harness reads frozen CSV exports for
  selected voice-quality metrics. The committed fixtures layer an openSMILE
  eGeMAPSv02 export for local jitter/shimmer over the analyzer-captured CPPS
  continuity row, reporting bias, MAE, RMSE, max absolute error, pass/fail
  counts, unchecked counts, and missing rates. The default benchmark harness
  requires no MATLAB or openSMILE runtime, and CPPS has no external anchor
  (see the CPPS reference paragraph below).
- PVQD v4 natural-speech acoustic drift is tracked through the same
  download-on-demand `pvqd-pilot` suite used by the perception model. The
  acoustic benchmark rows remain continuity checks; the perceptual claim lives
  only in the blessed `pvqd-perception-v3` model artifact and its held-out
  validation report.
- `public-seed` remains the whole-recording continuity baseline for history
  and comparisons.

CPPS reference: the reference implementation for `cpps_db` is Praat's own
`Get CPPS`, from Praat 6.1.38 as bundled in `praat-parselmouth` 0.4.7 (locked in
`uv.lock` and in the browser runtime lock). Clinical measures such as the AVQI
use Praat's CPPS. VoiceSauce, ADSV and other tools smooth and fit the trend line
differently, so a comparison against them would measure differences between CPPS
definitions, and the project does not add one. The settings, defined in
`extract_cpps` (`engine/voice_quality.py`), are: `To PowerCepstrogram` with pitch
floor 60 Hz, time step 0.002 s, maximum frequency 5000 Hz and pre-emphasis from
50 Hz; then `Get CPPS` with tilt subtracted before smoothing, time-averaging
window 0.01 s, quefrency-averaging window 0.001 s, peak search between 60 Hz and
330 Hz, tolerance 0.05, parabolic interpolation, trend-line quefrency range
passed as 0.001 s to 0 (Praat 6.1.38 treats a maximum at or below the minimum as
the full quefrency range), exponential-decay trend line and robust fit. A change to
the Praat version or any of these settings is a method change (see below).

#### OPENGLOT

[OPENGLOT](../benchmarks/validation/OPENGLOT.md) compares H1-H2 with
differentiated glottal flow.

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
| `resonance_f1_f3` | experimental |
| `speaker_similarity` | experimental |

- Speaker similarity is a tracking cue, not speaker verification: Progress compares
  each recording with the earliest compatible saved recording, and installed analysis
  can compare with a reference the user enrolls.
  It is surfaced as experimental because it depends on an optional neural
  embedding model and a user-provided reference, not on the acoustic benchmark
  lanes that anchor pitch and formants.

## Capture conditions

Stored `audio_info` includes the source sample rate and estimated SNR. The noise floor
is the 10th percentile of nonzero unvoiced frame power in dBFS. `spl_stability_db`
is the interquartile range of nonzero voiced frame levels in dB. Both use the SNR
estimator's 25 ms frames. The spread includes changes in speaking volume.

Effective bandwidth uses Nyquist directly at sample rates up to 8 kHz. At higher
rates it requires a 6 dB drop into 4–4.6 kHz from the stronger of the 2–3.2 kHz
reference and 3.2–4 kHz band. A deep cutoff puts the 5.6–7 kHz floor at least
40 and 20 dB below these bands, respectively. Noise added after filtering can
mask that drop. The detector also accepts a smooth floor at least 8 dB below
the reference if most of the drop has already occurred by 4.6–5.4 kHz.
For a detected cutoff it reports the highest 200 Hz band center up to 4 kHz
within 6 dB of the reference. Otherwise it reports the analysis ceiling (up to
8 kHz). Insufficient spectrum gives no estimate. At or below 4 kHz,
`low_effective_bandwidth` flags formant and resonance scale evidence.

Microphone capture can supply a 128-bit SHA-256 prefix over a local random salt
and the browser's device ID. The audio context's sample rate can change with
the output device and is stored separately. Clearing site data changes the salt.
Uploads without a setup token have no device identity. Re-analysis keeps the
original token.

`compare_capture_conditions` reports different known setup tokens, sample rates
on opposite sides of the 16 kHz analysis threshold or at least a factor of two
apart, bandwidths on opposite sides of the 4 kHz cutoff, and noise floor or
SNR differences of at least 15 dB. These thresholds are heuristics. Missing
fields supply no evidence of a mismatch.

## Runtime evidence status

The API and dashboard surface these tiers per metric in completed analysis
payloads as `evidence_status`. This is separate from per-recording
`metric_evidence` confidence: confidence describes whether a measurement in a
specific recording is degraded, while `evidence_status` describes the
benchmark or documentation support behind the metric family.

## Tolerance policy

Continuity suites use the shared tolerances in
`src/vocal_analyzer/benchmark_reader/tolerances.py`. Gold-standard rows can also carry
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

## Platform differences

Differences between native arm64 macOS and x86_64 builds of the same versions
are listed in [validation-platform-differences.md](validation-platform-differences.md).

## Validation reports

Benchmark validation reports include machine-readable non-claims,
evidence-scope text, and expected-value aggregate statistics (bias, MAE,
median absolute error, RMSE, max absolute error, missing counts, and pass/fail
counts) describing the checked benchmark rows. Stressor sections evaluate
agreement, bias/drift, missing-rate, warning-behavior, confidence-downgrade,
and stability signals rather than correlation alone.

## Perceptual model methodology

How perceptual models are trained, split by speaker and reported is described in
[validation-perceptual-models.md](validation-perceptual-models.md).

## Method changes that affect evidence

Method changes that move stored numbers or an evidence tier are listed in
[validation-method-changes.md](validation-method-changes.md).

## No-change repeatability

`make bench-no-change` measures how far the metrics listed in `benchmarks/no_change.py` move
between recordings of a voice that did not change. The standard error of measurement (SEM) is
the pooled within-group SD, where a group is one speaker's recordings in one stratum;
MDC95 = 1.96 · √2 · SEM is the difference two recordings of an unchanged voice exceed 5 % of
the time. A pair whose true change is MDC95 exceeds it only half the time, and exceeding it
80 % of the time takes a true change of 1.43 × MDC95.
The per-metric table is in
[benchmarks/NO_CHANGE.md](../benchmarks/NO_CHANGE.md). On same-session read speech at a157e5400,
MDC95 for a single sentence is 26 Hz in median F0 and 157–183 Hz in formant dispersion; for
48 s of sentences it is 7.6 Hz and 94 Hz. The matched-sentence pilot covers three speakers on different days.
Device replay tests separately measure false progress with known and unknown setups.

Compare and Progress use the 3.7 s same-sentence and 48 s MDC95 values as interim floors for pitch
and formant dispersion. Both interpolate by the shorter recording's length. Compare
labels smaller differences **steady** only across compatible methods and setups. Expressiveness shows the
measurement without a direction label.

## Known limits

Vocal Analyzer does not claim:

- Perceived-gender correlation or listener-outcome prediction.
- Perceptual prediction outside the PVQD CAPE-V severity, roughness, breathiness and
  strain boundary. PVQD perception holds only within that corpus's recording
  protocol and population, not arbitrary microphones, tasks, languages or noise; its
  MAE is typical held-out error, not a per-recording interval.
- Transfeminine outcome validation.
- Accent, dialect, device, microphone, room, codec or population robustness beyond
  the exact benchmark rows and synthetic stressors tested.
- Clinical diagnosis or voice-health screening.
- Speaker verification.
- Pronunciation scoring, accent assessment or phone-level correctness from the
  optional alignment layers.

The preferred voice-quality ladder is H1*-A3*, then corrected H1*-H2*, then
eligible raw H1-H2. Undefined harmonicity is
unavailable (`null`), not 0 dB.

### Uncited-but-tested thresholds

Some detector thresholds are tuned operating points with no literature source. They
are documented where they are defined and covered by tests: the sibilant detector's
high-band ratio, relative-dB, zero-crossing, segment-duration, segment-gap and
center-of-gravity floors (`engine/sibilants.py`); the realtime analysis windows
(`rust/crates/vocal-core/src/analyzer.rs`) and adaptive noise-floor gate
(`rust/crates/vocal-core/src/voicing_gate.rs`); the formant-ceiling search's
plausibility bands and identity-continuity weight and tolerance
(`engine/formant_scoring.py`: `PLAUSIBLE_*`, `FORMANT_IDENTITY_WEIGHT`,
`FORMANT_IDENTITY_TOLERANCE_RATIO`); and the clipping-warning fraction and minimum
clipping run (`engine/quality.py`: `CLIPPING_WARNING_FRACTION`, `_MIN_CLIP_RUN_US`).

### Deferred

- Rated listener-study or partner-corpus work for perceived-gender perception.
- Wider speaker-diversity sweeps across metric families.
- Real-device, real-room, microphone and codec corpora with license-clean
  redistribution.
- More natural-speech pitch and formant anchors, and voice-quality anchors beyond PVQD.
- Phone and vowel alignment beyond English.
