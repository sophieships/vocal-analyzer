# Validation Report

- Suite: vocadito
- Run directory: `benchmarks/.artifacts/runs/vocadito-off/20261202T215032Z-75f3e50c`
- Timestamp: 2026-12-02T21:50:32.024587+00:00
- Git SHA: 75f3e50c3f4c3208cfd2bc11ac5b0d5b9d87d301
- License lane: public-open
- Comparison status: compared
- Validation boundary: Acoustic benchmark evidence only. These reports do not claim perceptual, listener, gender-classification, pathology, diagnostic, clinical, or outcome validation.

## Counts

- Result rows: 40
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

- `vocadito`: CC-BY-4.0; redistribution=attribution; url=https://zenodo.org/api/records/5578807/files/vocadito.zip/content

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
- `resonance_scale.fit_rms_db`: descriptive only
- `resonance_scale.interval_high`: descriptive only
- `resonance_scale.interval_low`: descriptive only
- `resonance_scale.scale`: descriptive only
- `resonance_scale.template_variety`: descriptive only
- `resonance_scale.voiced_s`: descriptive only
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

- `vocadito-01`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-02`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-03`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-04`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-05`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-06`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-07`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-08`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-09`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-10`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-11`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-12`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-13`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-14`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-15`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-16`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-17`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-18`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-19`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-20`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-21`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-22`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-23`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-24`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-25`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-26`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-27`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-28`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-29`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-30`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-31`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-32`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-33`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-34`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-35`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-36`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-37`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-38`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-39`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.
- `vocadito-40`: Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only.

## Pitch REF Frame Metrics

- `estimated_voiced_frames`: n=40, mean=1389.875, max=3034.0
- `false_voiced_rate`: n=40, mean=0.149945, max=0.635952
- `fine_pitch_abs_bias_hz`: n=40, mean=0.107549, max=0.556524
- `fine_pitch_bias_hz`: n=40, mean=-0.079163, max=0.227344
- `fine_pitch_mae_hz`: n=40, mean=0.786903, max=1.535859
- `fine_pitch_rmse_hz`: n=40, mean=1.824571, max=3.876702
- `frame_count`: n=40, mean=2038.45, max=3871.0
- `gross_pitch_error_rate`: n=40, mean=0.015102, max=0.521619
- `missing_rate`: n=40, mean=0.038571, max=0.317979
- `mutually_voiced_frames`: n=40, mean=1294.75, max=2953.0
- `octave_error_rate`: n=40, mean=0.013551, max=0.484479
- `reference_voiced_frames`: n=40, mean=1348.85, max=2964.0
- `vuv_agreement`: n=40, mean=0.924674, max=0.97954
