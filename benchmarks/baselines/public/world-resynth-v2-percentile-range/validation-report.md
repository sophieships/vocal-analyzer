# Validation Report

- Suite: world-resynth
- Run directory: `benchmarks/.artifacts/runs/world-resynth-off/20261202T214842Z-9e853c44`
- Timestamp: 2026-12-02T21:48:42.436481+00:00
- Git SHA: 9e853c44fdb57e1721b513137bb44dc210bde526
- License lane: public-open
- Comparison status: compared
- Validation boundary: Acoustic benchmark evidence only. These reports do not claim perceptual, listener, gender-classification, pathology, diagnostic, clinical, or outcome validation.

## Counts

- Result rows: 56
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

- `world_resynth`: LicenseRef-CMU-ARCTIC AND CC0-1.0 AND CC-BY-4.0; redistribution=attribution; url=generated://vocal-analyzer/world-resynth-v1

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
- `f0_tilt_coherence.coherence`: descriptive only
- `f0_tilt_coherence.score`: descriptive only
- `formants.f1_median`: externally anchored
- `formants.f2_median`: externally anchored
- `formants.f3_median`: externally anchored
- `formants.f4_median`: continuity-tested
- `formants.formant_ceiling_hz`: continuity-tested
- `formants.formant_dispersion_hz`: continuity-tested
- `formants.num_voiced_frames`: descriptive only
- `formants.per_vowel.aggregate.f1_median`: continuity-tested
- `formants.per_vowel.aggregate.f2_median`: continuity-tested
- `formants.per_vowel.aggregate.f3_median`: continuity-tested
- `formants.per_vowel.coverage`: descriptive only
- `formants.per_vowel.evidence.mean_stability`: descriptive only
- `formants.per_vowel.evidence.segment_count`: descriptive only
- `formants.per_vowel.evidence.vowel_class_count`: descriptive only
- `formants.per_vowel.formant_ceiling_hz`: descriptive only
- `formants.vtl_cm`: continuity-tested
- `formants.whole_recording.f1_median`: externally anchored
- `formants.whole_recording.f2_median`: externally anchored
- `formants.whole_recording.f3_median`: externally anchored
- `formants.whole_recording.f4_median`: continuity-tested
- `formants.whole_recording.formant_ceiling_hz`: continuity-tested
- `formants.whole_recording.formant_dispersion_hz`: continuity-tested
- `formants.whole_recording.num_voiced_frames`: descriptive only
- `formants.whole_recording.vtl_cm`: continuity-tested
- `harmonicity.mean_hnr_db`: continuity-tested
- `intensity.mean_db`: continuity-tested
- `pitch.effective_ceiling_hz`: descriptive only
- `pitch.effective_floor_hz`: descriptive only
- `pitch.iqr_hz`: descriptive only
- `pitch.max`: externally anchored
- `pitch.mean`: externally anchored
- `pitch.median`: externally anchored
- `pitch.min`: externally anchored
- `pitch.p25_hz`: descriptive only
- `pitch.p5_hz`: descriptive only
- `pitch.p75_hz`: descriptive only
- `pitch.p95_hz`: descriptive only
- `pitch.percentage_voiced`: continuity-tested
- `pitch.pitch_dynamism_quotient`: descriptive only
- `pitch.range`: continuity-tested
- `pitch.std_dev`: continuity-tested
- `pitch.std_dev_semitones`: continuity-tested
- `pitch_reference.effective_ceiling_hz`: descriptive only
- `pitch_reference.effective_floor_hz`: descriptive only
- `pitch_reference.gross_pitch_error_threshold`: descriptive only
- `pitch_reference.metrics.estimated_voiced_frames`: descriptive only
- `pitch_reference.metrics.false_voiced_rate`: descriptive only
- `pitch_reference.metrics.fine_pitch_abs_bias_hz`: descriptive only
- `pitch_reference.metrics.fine_pitch_bias_hz`: descriptive only
- `pitch_reference.metrics.fine_pitch_mae_hz`: descriptive only
- `pitch_reference.metrics.fine_pitch_rmse_hz`: descriptive only
- `pitch_reference.metrics.frame_count`: descriptive only
- `pitch_reference.metrics.gross_pitch_error_rate`: descriptive only
- `pitch_reference.metrics.missing_rate`: descriptive only
- `pitch_reference.metrics.mutually_voiced_frames`: descriptive only
- `pitch_reference.metrics.octave_error_rate`: descriptive only
- `pitch_reference.metrics.reference_voiced_frames`: descriptive only
- `pitch_reference.metrics.vuv_agreement`: descriptive only
- `pitch_reference.time_step_s`: descriptive only
- `sibilants.center_of_gravity_hz`: continuity-tested
- `sibilants.kurtosis`: continuity-tested
- `sibilants.segment_count`: descriptive only
- `sibilants.skewness`: continuity-tested
- `sibilants.spread_hz`: continuity-tested
- `sibilants.total_duration_s`: descriptive only
- `speaker_similarity.score`: experimental
- `spectral_tilt`: descriptive only
- `voice_quality.alpha_ratio_db`: descriptive only
- `voice_quality.corrected_h1_h2_db`: continuity-tested
- `voice_quality.cpps_db`: continuity-tested
- `voice_quality.h1_a3_db`: continuity-tested
- `voice_quality.hammarberg_index_db`: descriptive only
- `voice_quality.jitter_local_percent`: externally anchored
- `voice_quality.raw_h1_h2_db`: continuity-tested
- `voice_quality.shimmer_local_percent`: externally anchored
- `voice_quality.spectral_slope_db_per_oct`: descriptive only
- `voice_quality_perception.breathiness`: externally validated perception
- `voice_quality_perception.roughness`: externally validated perception
- `voice_quality_perception.severity`: externally validated perception
- `voice_quality_perception.strain`: externally validated perception

## Entry Boundaries

- `world-cmu-bdl-flat-250`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-cmu-bdl-flat-275`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-cmu-bdl-flat-300`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-cmu-bdl-rise-200-320`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-cmu-bdl-fall-320-200`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-cmu-bdl-vuv-275`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-cmu-bdl-steps-220-311`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-cmu-bdl-expressive-arch-vibrato`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-cmu-rms-flat-250`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-cmu-rms-flat-275`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-cmu-rms-flat-300`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-cmu-rms-rise-200-320`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-cmu-rms-fall-320-200`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-cmu-rms-vuv-275`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-cmu-rms-steps-220-311`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-cmu-rms-expressive-arch-vibrato`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-cmu-slt-flat-250`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-cmu-slt-flat-275`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-cmu-slt-flat-300`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-cmu-slt-rise-200-320`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-cmu-slt-fall-320-200`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-cmu-slt-vuv-275`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-cmu-slt-steps-220-311`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-cmu-slt-expressive-arch-vibrato`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-cmu-clb-flat-250`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-cmu-clb-flat-275`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-cmu-clb-flat-300`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-cmu-clb-rise-200-320`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-cmu-clb-fall-320-200`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-cmu-clb-vuv-275`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-cmu-clb-steps-220-311`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-cmu-clb-expressive-arch-vibrato`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-thorsten-flat-250`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-thorsten-flat-275`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-thorsten-flat-300`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-thorsten-rise-200-320`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-thorsten-fall-320-200`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-thorsten-vuv-275`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-thorsten-steps-220-311`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-thorsten-expressive-arch-vibrato`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-spaa-f-a-flat-250`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-spaa-f-a-flat-275`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-spaa-f-a-flat-300`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-spaa-f-a-rise-200-320`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-spaa-f-a-fall-320-200`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-spaa-f-a-vuv-275`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-spaa-f-a-steps-220-311`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-spaa-f-a-expressive-arch-vibrato`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-spaa-m-a-flat-250`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-spaa-m-a-flat-275`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-spaa-m-a-flat-300`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-spaa-m-a-rise-200-320`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-spaa-m-a-fall-320-200`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-spaa-m-a-vuv-275`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-spaa-m-a-steps-220-311`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.
- `world-spaa-m-a-expressive-arch-vibrato`: Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD vocoder artefacts are part of the measured signal. Acoustic pitch only.

## Pitch REF Frame Metrics

- `estimated_voiced_frames`: n=56, mean=316.089286, max=613.0
- `false_voiced_rate`: n=56, mean=0.026654, max=0.679245
- `fine_pitch_abs_bias_hz`: n=56, mean=0.351799, max=1.116623
- `fine_pitch_bias_hz`: n=56, mean=-0.348844, max=0.050367
- `fine_pitch_mae_hz`: n=56, mean=1.398744, max=2.705532
- `fine_pitch_rmse_hz`: n=56, mean=2.945532, max=6.274406
- `frame_count`: n=56, mean=426.232143, max=657.0
- `gross_pitch_error_rate`: n=56, mean=0.002005, max=0.014423
- `missing_rate`: n=56, mean=0.168335, max=0.277567
- `mutually_voiced_frames`: n=56, mean=311.607143, max=613.0
- `octave_error_rate`: n=56, mean=8.5e-05, max=0.004785
- `reference_voiced_frames`: n=56, mean=361.160714, max=625.0
- `vuv_agreement`: n=56, mean=0.856402, max=0.981735
