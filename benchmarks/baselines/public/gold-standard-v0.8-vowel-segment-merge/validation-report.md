# Validation Report

- Suite: gold-standard
- Run directory: `benchmarks/.artifacts/runs/20261011T075653Z-b785f766`
- Timestamp: 2026-10-11T07:56:53.619737+00:00
- Git SHA: b785f766f489e911d2365bfdbdccefc466bba7d8
- License lane: gold-standard
- Comparison status: compared
- Validation boundary: Acoustic benchmark evidence only. These reports do not claim perceptual, listener, gender-classification, pathology, diagnostic, clinical, or outcome validation.

## Counts

- Result rows: 49
- Run failures: 0
- Comparison failures: 0
- Comparison warnings: 2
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

- `ptdb_tug_speech_data`: ODbL-1.0; redistribution=attribution; url=https://www2.spsc.tugraz.at/databases/PTDB-TUG/SPEECH%20DATA
- `spaa_vowels`: CC-BY-4.0; redistribution=attribution; url=https://zenodo.org/api/records/17611711/files/SpAA-LAB/Vowels-Recordings-vowels.zip/content
- `synthetic_formants`: MIT; redistribution=free; url=generated://vocal-analyzer/synthetic-formants-v1

## Expected-Value Deviations

- None

## Expected-Value Aggregate Statistics

- Rows with expected values: 46
- Metrics: 5
- Note: Aggregate agreement statistics summarize expected-value benchmark rows only; they are not population accuracy, perception, or clinical validation.
- `formants.f1_median`: n=22, expected=22, missing=0, pass=22, fail=0, warn=0, unchecked=0, bias=12.481818, mae=13.1, medae=3.4, rmse=22.405397, max_abs=67.7, loa=[-24.845353, 49.80899]
- `formants.f2_median`: n=22, expected=22, missing=0, pass=22, fail=0, warn=0, unchecked=0, bias=11.190909, mae=13.518182, medae=1.1, rmse=30.708734, max_abs=100.2, loa=[-46.178271, 68.560089]
- `formants.f3_median`: n=22, expected=22, missing=0, pass=22, fail=0, warn=0, unchecked=0, bias=14.986364, mae=19.640909, medae=2.8, rmse=33.965591, max_abs=100.4, loa=[-46.161607, 76.134334]
- `pitch.mean`: n=24, expected=24, missing=0, pass=24, fail=0, warn=0, unchecked=0, bias=3.321617, mae=4.089644, medae=2.044469, rmse=7.183069, max_abs=26.648799, loa=[-9.429982, 16.073216]
- `pitch.median`: n=24, expected=24, missing=0, pass=24, fail=0, warn=0, unchecked=0, bias=0.633457, mae=2.22995, medae=1.408945, rmse=3.384719, max_abs=9.931628, loa=[-6.023538, 7.290452]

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
- `voice_quality.residual_h1_db`: experimental
- `voice_quality.shimmer_local_percent`: externally anchored
- `voice_quality.spectral_slope_db_per_oct`: descriptive only
- `voice_quality_perception.breathiness`: externally validated perception
- `voice_quality_perception.roughness`: externally validated perception
- `voice_quality_perception.severity`: externally validated perception
- `voice_quality_perception.strain`: externally validated perception

## Entry Boundaries

- `ptdb-tug-f01-sa1`: External acoustic pitch reference only; not a perceptual validation claim.
- `ptdb-tug-f01-si455`: External acoustic pitch reference only; not a perceptual validation claim.
- `ptdb-tug-f02-sa2`: External acoustic pitch reference only; not a perceptual validation claim.
- `ptdb-tug-f02-sx48`: External acoustic pitch reference only; not a perceptual validation claim.
- `ptdb-tug-f03-sa1`: External acoustic pitch reference only; not a perceptual validation claim.
- `ptdb-tug-f03-si831`: External acoustic pitch reference only; not a perceptual validation claim.
- `ptdb-tug-f04-sa2`: External acoustic pitch reference only; not a perceptual validation claim.
- `ptdb-tug-f04-sx138`: External acoustic pitch reference only; not a perceptual validation claim.
- `ptdb-tug-f05-sa1`: External acoustic pitch reference only; not a perceptual validation claim.
- `ptdb-tug-f05-si1209`: External acoustic pitch reference only; not a perceptual validation claim.
- `ptdb-tug-f06-sa2`: External acoustic pitch reference only; not a perceptual validation claim.
- `ptdb-tug-f06-sx228`: External acoustic pitch reference only; not a perceptual validation claim.
- `ptdb-tug-m01-sa1`: External acoustic pitch reference only; not a perceptual validation claim.
- `ptdb-tug-m01-sx8`: External acoustic pitch reference only; not a perceptual validation claim.
- `ptdb-tug-m02-sa2`: External acoustic pitch reference only; not a perceptual validation claim.
- `ptdb-tug-m02-si642`: External acoustic pitch reference only; not a perceptual validation claim.
- `ptdb-tug-m03-sa1`: External acoustic pitch reference only; not a perceptual validation claim.
- `ptdb-tug-m03-sx93`: External acoustic pitch reference only; not a perceptual validation claim.
- `ptdb-tug-m04-sa2`: External acoustic pitch reference only; not a perceptual validation claim.
- `ptdb-tug-m04-si1020`: External acoustic pitch reference only; not a perceptual validation claim.
- `ptdb-tug-m05-sa1`: External acoustic pitch reference only; not a perceptual validation claim.
- `ptdb-tug-m05-sx183`: External acoustic pitch reference only; not a perceptual validation claim.
- `ptdb-tug-m06-sa2`: External acoustic pitch reference only; not a perceptual validation claim.
- `ptdb-tug-m06-si1398`: External acoustic pitch reference only; not a perceptual validation claim.
- `gold-standard-spaa-female-a`: Licensed acoustic formant reproducibility anchor only; not perceptual, listener, gender-classification, or clinical validation.
- `gold-standard-spaa-female-e`: Licensed acoustic formant reproducibility anchor only; not perceptual, listener, gender-classification, or clinical validation.
- `gold-standard-spaa-female-i`: Licensed acoustic formant reproducibility anchor only; not perceptual, listener, gender-classification, or clinical validation.
- `gold-standard-spaa-female-o`: Licensed acoustic formant reproducibility anchor only; not perceptual, listener, gender-classification, or clinical validation.
- `gold-standard-spaa-female-u`: Licensed acoustic formant reproducibility anchor only; not perceptual, listener, gender-classification, or clinical validation.
- `gold-standard-spaa-male-a`: Licensed acoustic formant reproducibility anchor only; not perceptual, listener, gender-classification, or clinical validation.
- `gold-standard-spaa-male-e`: Licensed acoustic formant reproducibility anchor only; not perceptual, listener, gender-classification, or clinical validation.
- `gold-standard-spaa-male-i`: Licensed acoustic formant reproducibility anchor only; not perceptual, listener, gender-classification, or clinical validation.
- `gold-standard-spaa-male-o`: Licensed acoustic formant reproducibility anchor only; not perceptual, listener, gender-classification, or clinical validation.
- `gold-standard-spaa-male-u`: Licensed acoustic formant reproducibility anchor only; not perceptual, listener, gender-classification, or clinical validation.
- `synthetic-formant-male_like-low_f0-a`: Project-generated synthetic acoustic formant fixture only; not natural-speech validation and not perceptual, listener, gender-classification, diagnostic, pathology, clinical, speaker-identity, or outcome validation.
- `synthetic-formant-male_like-low_f0-i`: Project-generated synthetic acoustic formant fixture only; not natural-speech validation and not perceptual, listener, gender-classification, diagnostic, pathology, clinical, speaker-identity, or outcome validation.
- `synthetic-formant-male_like-mid_f0-a`: Project-generated synthetic acoustic formant fixture only; not natural-speech validation and not perceptual, listener, gender-classification, diagnostic, pathology, clinical, speaker-identity, or outcome validation.
- `synthetic-formant-male_like-mid_f0-i`: Project-generated synthetic acoustic formant fixture only; not natural-speech validation and not perceptual, listener, gender-classification, diagnostic, pathology, clinical, speaker-identity, or outcome validation.
- `synthetic-formant-male_like-high_f0-a`: Project-generated synthetic acoustic formant fixture only; not natural-speech validation and not perceptual, listener, gender-classification, diagnostic, pathology, clinical, speaker-identity, or outcome validation.
- `synthetic-formant-male_like-high_f0-i`: Project-generated synthetic acoustic formant fixture only; not natural-speech validation and not perceptual, listener, gender-classification, diagnostic, pathology, clinical, speaker-identity, or outcome validation.
- `synthetic-formant-female_like-low_f0-a`: Project-generated synthetic acoustic formant fixture only; not natural-speech validation and not perceptual, listener, gender-classification, diagnostic, pathology, clinical, speaker-identity, or outcome validation.
- `synthetic-formant-female_like-low_f0-i`: Project-generated synthetic acoustic formant fixture only; not natural-speech validation and not perceptual, listener, gender-classification, diagnostic, pathology, clinical, speaker-identity, or outcome validation.
- `synthetic-formant-female_like-mid_f0-a`: Project-generated synthetic acoustic formant fixture only; not natural-speech validation and not perceptual, listener, gender-classification, diagnostic, pathology, clinical, speaker-identity, or outcome validation.
- `synthetic-formant-female_like-mid_f0-i`: Project-generated synthetic acoustic formant fixture only; not natural-speech validation and not perceptual, listener, gender-classification, diagnostic, pathology, clinical, speaker-identity, or outcome validation.
- `synthetic-formant-female_like-high_f0-a`: Project-generated synthetic acoustic formant fixture only; not natural-speech validation and not perceptual, listener, gender-classification, diagnostic, pathology, clinical, speaker-identity, or outcome validation.
- `synthetic-formant-female_like-high_f0-i`: Project-generated synthetic acoustic formant fixture only; not natural-speech validation and not perceptual, listener, gender-classification, diagnostic, pathology, clinical, speaker-identity, or outcome validation.
- `synthetic-vq-clean-a`: Project-generated acoustic voice-quality seeded-noise fixture only; not natural-speech validation and not perceptual, listener, gender-classification, diagnostic, pathology, clinical, speaker-identity, or outcome validation.
- `synthetic-vq-breathy-a`: Project-generated acoustic voice-quality seeded-noise fixture only; not natural-speech validation and not perceptual, listener, gender-classification, diagnostic, pathology, clinical, speaker-identity, or outcome validation.
- `synthetic-vq-rough-a`: Project-generated acoustic voice-quality seeded-noise fixture only; not natural-speech validation and not perceptual, listener, gender-classification, diagnostic, pathology, clinical, speaker-identity, or outcome validation.

## Pitch REF Frame Metrics

- `estimated_voiced_frames`: n=24, mean=169.75, max=314.0
- `false_voiced_rate`: n=24, mean=0.041783, max=0.134441
- `fine_pitch_abs_bias_hz`: n=24, mean=0.798771, max=3.421855
- `fine_pitch_bias_hz`: n=24, mean=-0.659911, max=0.494966
- `fine_pitch_mae_hz`: n=24, mean=3.263888, max=5.311953
- `fine_pitch_rmse_hz`: n=24, mean=4.715154, max=7.455049
- `frame_count`: n=24, mean=727.166667, max=910.0
- `gross_pitch_error_rate`: n=24, mean=0.020279, max=0.289017
- `missing_rate`: n=24, mean=0.136431, max=0.5
- `mutually_voiced_frames`: n=24, mean=145.75, max=260.0
- `octave_error_rate`: n=24, mean=0.019197, max=0.289017
- `reference_voiced_frames`: n=24, mean=168.041667, max=281.0
- `vuv_agreement`: n=24, mean=0.936699, max=0.967883

## Voice-Quality Acoustic Metrics

- Rows: 3
- `voice_quality.cpps_db`: n=3, missing_rate=0.0, mean=19.173333, min=15.67, max=23.35, tier=continuity-tested
- `harmonicity.mean_hnr_db`: n=3, missing_rate=0.0, mean=38.466667, min=17.2, max=72.6, tier=continuity-tested
- `voice_quality.residual_h1_db`: n=0, missing_rate=1.0, mean=None, min=None, max=None, tier=experimental
- `voice_quality.corrected_h1_h2_db`: n=3, missing_rate=0.0, mean=2.106667, min=2.05, max=2.15, tier=continuity-tested
- `voice_quality.raw_h1_h2_db`: n=3, missing_rate=0.0, mean=1.316667, min=1.31, max=1.32, tier=continuity-tested
- `voice_quality.h1_a3_db`: n=3, missing_rate=0.0, mean=4.066667, min=2.65, max=5.45, tier=continuity-tested
- `voice_quality.alpha_ratio_db`: n=3, missing_rate=0.0, mean=-7.056667, min=-7.07, max=-7.04, tier=descriptive only
- `voice_quality.hammarberg_index_db`: n=3, missing_rate=0.0, mean=11.4, min=11.37, max=11.42, tier=descriptive only
- `voice_quality.spectral_slope_db_per_oct`: n=3, missing_rate=0.0, mean=-8.44, min=-9.71, max=-6.98, tier=descriptive only
- `voice_quality.jitter_local_percent`: n=3, missing_rate=0.0, mean=0.014667, min=0.001, max=0.032, tier=externally anchored
- `voice_quality.shimmer_local_percent`: n=3, missing_rate=0.0, mean=0.445333, min=0.005, max=0.968, tier=externally anchored

## Voice-Quality Comparator Agreement

- Comparator `voice_quality_offline` rows: 3
- Note: Comparator agreement summarizes offline acoustic references for benchmark rows only; it is not perceptual, diagnostic, pathology, clinical, or outcome validation.
- Statuses: ok=3
- `voice_quality.cpps_db`: n=3, missing_rate=0.0, pass=3, fail=0, unchecked=0, bias=0.063333, mae=0.063333, rmse=0.066583, max_abs=0.09
- `voice_quality.jitter_local_percent`: n=3, missing_rate=0.0, pass=3, fail=0, unchecked=0, bias=-0.000672, mae=0.000672, rmse=0.000723, max_abs=0.00102
- `voice_quality.shimmer_local_percent`: n=3, missing_rate=0.0, pass=1, fail=2, unchecked=0, bias=-0.771411, mae=0.771411, rmse=0.930444, max_abs=1.446749
- Confidence: high=3
