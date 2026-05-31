# Validation Report

- Suite: pvqd-pilot
- Run directory: `~/repos/vocal-analyzer/benchmarks/.artifacts/runs/20260531T055206Z-ae3ac28`
- Timestamp: 2026-05-31T05:52:06.742122+00:00
- Git SHA: ae3ac28a8b580f63cf6e6c6e35779b912c0a01b3
- License lane: gold-standard
- Comparison status: compared
- Validation boundary: Acoustic benchmark evidence only. These reports do not claim perceptual, listener, gender-classification, pathology, diagnostic, clinical, or outcome validation.

## Counts

- Result rows: 3
- Run failures: 0
- Comparison failures: 0
- Comparison warnings: 0
- Comparison info: 0

## Validation Scope

- Externally Anchored: Selected acoustic pitch, formant, and synthetic voice-quality checks compare analyzer output with explicit acoustic references or generated fixtures.
- Continuity Tested: Blessed benchmark suites check that descriptive acoustic outputs and recording-condition warnings remain stable within documented tolerances.
- Descriptive Only: Metrics describe acoustic properties in the analyzed recording; they are not validated perceptual, demographic, clinical, or outcome predictors.
- Experimental: Speaker similarity is a user-enrolled acoustic cue and is not speaker verification.

## Non-Claims

- No perceptual-correlation or listener-outcome prediction claim.
- No gender-classification claim.
- No transfeminine outcome-validation claim.
- No pathology, clinical diagnosis, screening, or treatment guidance claim.
- No speaker-verification or identity-validation claim.
- No accent, dialect, language, device, or population robustness claim beyond the tested rows.

## Corpus Provenance

- `pvqd_v4`: CC-BY-4.0; redistribution=attribution; url=https://data.mendeley.com/public-api/datasets/9dz247gnyb

## Expected-Value Deviations

- None

## Expected-Value Aggregate Statistics

- Rows with expected values: 0
- Metrics: 0
- Note: Aggregate agreement statistics summarize expected-value benchmark rows only; they are not population accuracy, perception, or clinical validation.

## Baseline Drift

- None

## Evidence Tiers

- `audio_info.duration_seconds`: descriptive only
- `audio_info.estimated_snr_db`: descriptive only
- `audio_info.num_channels`: descriptive only
- `audio_info.sample_rate`: descriptive only
- `f0_tilt_coherence.score`: descriptive only
- `formants.f1_median`: continuity-tested
- `formants.f2_median`: continuity-tested
- `formants.f3_median`: continuity-tested
- `formants.f4_median`: continuity-tested
- `formants.formant_ceiling_hz`: continuity-tested
- `formants.formant_dispersion_hz`: continuity-tested
- `formants.num_voiced_frames`: descriptive only
- `formants.per_vowel.aggregate.f1_median`: continuity-tested
- `formants.per_vowel.aggregate.f2_median`: continuity-tested
- `formants.per_vowel.aggregate.f3_median`: continuity-tested
- `formants.per_vowel.evidence.mean_stability`: descriptive only
- `formants.per_vowel.evidence.segment_count`: descriptive only
- `formants.per_vowel.evidence.vowel_class_count`: descriptive only
- `formants.vtl_cm`: continuity-tested
- `formants.whole_recording.f1_median`: descriptive only
- `formants.whole_recording.f2_median`: descriptive only
- `formants.whole_recording.f3_median`: descriptive only
- `formants.whole_recording.f4_median`: descriptive only
- `formants.whole_recording.formant_ceiling_hz`: descriptive only
- `formants.whole_recording.formant_dispersion_hz`: descriptive only
- `formants.whole_recording.num_voiced_frames`: descriptive only
- `formants.whole_recording.vtl_cm`: descriptive only
- `harmonicity.mean_hnr_db`: continuity-tested
- `intensity.mean_db`: continuity-tested
- `pitch.effective_ceiling_hz`: descriptive only
- `pitch.effective_floor_hz`: descriptive only
- `pitch.iqr_hz`: descriptive only
- `pitch.max`: continuity-tested
- `pitch.mean`: continuity-tested
- `pitch.median`: continuity-tested
- `pitch.min`: continuity-tested
- `pitch.p25_hz`: descriptive only
- `pitch.p5_hz`: descriptive only
- `pitch.p75_hz`: descriptive only
- `pitch.p95_hz`: descriptive only
- `pitch.percentage_voiced`: continuity-tested
- `pitch.pitch_dynamism_quotient`: descriptive only
- `pitch.range`: continuity-tested
- `pitch.std_dev`: continuity-tested
- `pitch.std_dev_semitones`: continuity-tested
- `sibilants.center_of_gravity_hz`: continuity-tested
- `sibilants.kurtosis`: continuity-tested
- `sibilants.segment_count`: descriptive only
- `sibilants.skewness`: continuity-tested
- `sibilants.spread_hz`: continuity-tested
- `sibilants.total_duration_s`: descriptive only
- `spectral_tilt`: descriptive only
- `voice_quality.alpha_ratio_db`: descriptive only
- `voice_quality.corrected_h1_h2_db`: continuity-tested
- `voice_quality.cpps_db`: continuity-tested
- `voice_quality.h1_a3_db`: continuity-tested
- `voice_quality.hammarberg_index_db`: descriptive only
- `voice_quality.jitter_local_percent`: continuity-tested
- `voice_quality.raw_h1_h2_db`: continuity-tested
- `voice_quality.residual_h1_db`: continuity-tested
- `voice_quality.shimmer_local_percent`: continuity-tested
- `voice_quality.spectral_slope_db_per_oct`: descriptive only

## Entry Boundaries

- `pvqd-bl01-enss`: Licensed natural-speech acoustic coverage only; not perceptual, listener, diagnostic, pathology, clinical, or outcome validation.
- `pvqd-bl02-enss`: Licensed natural-speech acoustic coverage only; not perceptual, listener, diagnostic, pathology, clinical, or outcome validation.
- `pvqd-bl03-enss`: Licensed natural-speech acoustic coverage only; not perceptual, listener, diagnostic, pathology, clinical, or outcome validation.
