# Validation Report

- Suite: gold-standard
- Run directory: `benchmarks/.artifacts/runs/20261212T112553Z-b4d533bab`
- Timestamp: 2026-12-12T11:25:53.723220+00:00
- Git SHA: b4d533babfb60c6ad615e28ee4e5bfe52b8955ef
- License lane: gold-standard
- Comparison status: compared
- Validation boundary: Acoustic benchmark evidence only. These reports do not claim perceptual, listener, gender-classification, pathology, diagnostic, clinical, or outcome validation.

## Counts

- Result rows: 79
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

- `cmu_bdl`: LicenseRef-CMU-ARCTIC; redistribution=free; url=https://sourceforge.net/projects/o-milo/files/Omilo/linux/voices/cmu_us_bdl_arctic-0.95-release.tar.bz2/download
- `cmu_jmk`: LicenseRef-CMU-ARCTIC; redistribution=free; url=https://sourceforge.net/projects/o-milo/files/Omilo/linux/voices/cmu_us_jmk_arctic-0.95-release.tar.bz2/download
- `cmu_slt`: LicenseRef-CMU-ARCTIC; redistribution=free; url=https://sourceforge.net/projects/o-milo/files/Omilo/linux/voices/cmu_us_slt_arctic-0.95-release.tar.bz2/download
- `ptdb_tug_speech_data`: ODbL-1.0; redistribution=attribution; url=https://www2.spsc.tugraz.at/databases/PTDB-TUG/SPEECH%20DATA
- `spaa_vowels`: CC-BY-4.0; redistribution=attribution; url=https://zenodo.org/api/records/17611711/files/SpAA-LAB/Vowels-Recordings-vowels.zip/content
- `synthetic_formants`: MIT; redistribution=free; url=generated://vocal-analyzer/synthetic-formants-v1

## Expected-Value Deviations

- None

## Expected-Value Aggregate Statistics

- Rows with expected values: 76
- Metrics: 5
- Note: Aggregate agreement statistics summarize expected-value benchmark rows only; they are not population accuracy, perception, or clinical validation.
- `formants.f1_median`: n=22, expected=22, missing=0, pass=22, fail=0, warn=0, unchecked=0, bias=12.631818, mae=13.222727, medae=2.95, rmse=22.480001, max_abs=67.6, loa=[-24.67279, 49.936427]
- `formants.f2_median`: n=22, expected=22, missing=0, pass=22, fail=0, warn=0, unchecked=0, bias=11.390909, mae=13.790909, medae=2.4, rmse=30.72121, max_abs=100.2, loa=[-45.846585, 68.628404]
- `formants.f3_median`: n=22, expected=22, missing=0, pass=22, fail=0, warn=0, unchecked=0, bias=14.968182, mae=20.086364, medae=3.85, rmse=34.154708, max_abs=100.3, loa=[-46.620073, 76.556436]
- `pitch.mean`: n=54, expected=54, missing=0, pass=54, fail=0, warn=0, unchecked=0, bias=1.294774, mae=3.014057, medae=1.617457, rmse=5.512536, max_abs=28.348799, loa=[-9.306152, 11.895701]
- `pitch.median`: n=54, expected=54, missing=0, pass=54, fail=0, warn=0, unchecked=0, bias=-0.359945, mae=2.639514, medae=1.4, rmse=3.988699, max_abs=11.435, loa=[-8.219007, 7.499117]

## Baseline Drift

- None

## Evidence Tiers

- `audio_info.duration_seconds`: descriptive only
- `audio_info.effective_bandwidth_hz`: descriptive only
- `audio_info.estimated_snr_db`: descriptive only
- `audio_info.noise_floor_dbfs`: descriptive only
- `audio_info.num_channels`: descriptive only
- `audio_info.sample_rate`: descriptive only
- `audio_info.spl_stability_db`: descriptive only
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
- `pitch_reference.metrics.masked_frames`: descriptive only
- `pitch_reference.metrics.missing_rate`: descriptive only
- `pitch_reference.metrics.mutually_voiced_frames`: descriptive only
- `pitch_reference.metrics.octave_error_rate`: descriptive only
- `pitch_reference.metrics.reference_voiced_frames`: descriptive only
- `pitch_reference.metrics.vuv_agreement`: descriptive only
- `pitch_reference.time_step_s`: descriptive only
- `resonance_scale.fit_rms_db`: descriptive only
- `resonance_scale.interval_high`: descriptive only
- `resonance_scale.interval_low`: descriptive only
- `resonance_scale.scale`: experimental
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
- `arctic-egg-bdl-a0001`: Instrumental F0 reference for acoustic pitch extraction only; not a perceptual validation claim.
- `arctic-egg-bdl-a0010`: Instrumental F0 reference for acoustic pitch extraction only; not a perceptual validation claim.
- `arctic-egg-bdl-a0030`: Instrumental F0 reference for acoustic pitch extraction only; not a perceptual validation claim.
- `arctic-egg-bdl-a0050`: Instrumental F0 reference for acoustic pitch extraction only; not a perceptual validation claim.
- `arctic-egg-bdl-a0100`: Instrumental F0 reference for acoustic pitch extraction only; not a perceptual validation claim.
- `arctic-egg-bdl-a0200`: Instrumental F0 reference for acoustic pitch extraction only; not a perceptual validation claim.
- `arctic-egg-bdl-a0300`: Instrumental F0 reference for acoustic pitch extraction only; not a perceptual validation claim.
- `arctic-egg-bdl-a0400`: Instrumental F0 reference for acoustic pitch extraction only; not a perceptual validation claim.
- `arctic-egg-bdl-b0100`: Instrumental F0 reference for acoustic pitch extraction only; not a perceptual validation claim.
- `arctic-egg-bdl-b0200`: Instrumental F0 reference for acoustic pitch extraction only; not a perceptual validation claim.
- `arctic-egg-jmk-a0001`: Instrumental F0 reference for acoustic pitch extraction only; not a perceptual validation claim.
- `arctic-egg-jmk-a0010`: Instrumental F0 reference for acoustic pitch extraction only; not a perceptual validation claim.
- `arctic-egg-jmk-a0030`: Instrumental F0 reference for acoustic pitch extraction only; not a perceptual validation claim.
- `arctic-egg-jmk-a0050`: Instrumental F0 reference for acoustic pitch extraction only; not a perceptual validation claim.
- `arctic-egg-jmk-a0100`: Instrumental F0 reference for acoustic pitch extraction only; not a perceptual validation claim.
- `arctic-egg-jmk-a0200`: Instrumental F0 reference for acoustic pitch extraction only; not a perceptual validation claim.
- `arctic-egg-jmk-a0300`: Instrumental F0 reference for acoustic pitch extraction only; not a perceptual validation claim.
- `arctic-egg-jmk-a0400`: Instrumental F0 reference for acoustic pitch extraction only; not a perceptual validation claim.
- `arctic-egg-jmk-b0100`: Instrumental F0 reference for acoustic pitch extraction only; not a perceptual validation claim.
- `arctic-egg-jmk-b0200`: Instrumental F0 reference for acoustic pitch extraction only; not a perceptual validation claim.
- `arctic-egg-slt-a0001`: Instrumental F0 reference for acoustic pitch extraction only; not a perceptual validation claim.
- `arctic-egg-slt-a0010`: Instrumental F0 reference for acoustic pitch extraction only; not a perceptual validation claim.
- `arctic-egg-slt-a0030`: Instrumental F0 reference for acoustic pitch extraction only; not a perceptual validation claim.
- `arctic-egg-slt-a0050`: Instrumental F0 reference for acoustic pitch extraction only; not a perceptual validation claim.
- `arctic-egg-slt-a0100`: Instrumental F0 reference for acoustic pitch extraction only; not a perceptual validation claim.
- `arctic-egg-slt-a0200`: Instrumental F0 reference for acoustic pitch extraction only; not a perceptual validation claim.
- `arctic-egg-slt-a0300`: Instrumental F0 reference for acoustic pitch extraction only; not a perceptual validation claim.
- `arctic-egg-slt-a0400`: Instrumental F0 reference for acoustic pitch extraction only; not a perceptual validation claim.
- `arctic-egg-slt-b0100`: Instrumental F0 reference for acoustic pitch extraction only; not a perceptual validation claim.
- `arctic-egg-slt-b0200`: Instrumental F0 reference for acoustic pitch extraction only; not a perceptual validation claim.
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

- `estimated_voiced_frames`: n=54, mean=160.037037, max=338.0
- `false_voiced_rate`: n=54, mean=0.047141, max=0.173554
- `fine_pitch_abs_bias_hz`: n=54, mean=0.496628, max=1.553169
- `fine_pitch_bias_hz`: n=54, mean=0.153402, max=1.151891
- `fine_pitch_mae_hz`: n=54, mean=2.01595, max=4.790826
- `fine_pitch_rmse_hz`: n=54, mean=2.96138, max=6.745399
- `frame_count`: n=54, mean=463.185185, max=910.0
- `gross_pitch_error_rate`: n=54, mean=0.008112, max=0.266272
- `masked_frames`: n=30, mean=34.0, max=67.0
- `missing_rate`: n=54, mean=0.079465, max=0.655405
- `mutually_voiced_frames`: n=54, mean=147.277778, max=270.0
- `octave_error_rate`: n=54, mean=0.007996, max=0.266272
- `reference_voiced_frames`: n=54, mean=160.037037, max=281.0
- `vuv_agreement`: n=54, mean=0.947497, max=0.988636

## Voice-Quality Acoustic Metrics

- Rows: 3
- `voice_quality.cpps_db`: n=3, missing_rate=0.0, mean=19.233333, min=15.68, max=23.5, tier=continuity-tested
- `harmonicity.mean_hnr_db`: n=3, missing_rate=0.0, mean=34.0, min=21.6, max=50.3, tier=continuity-tested
- `voice_quality.corrected_h1_h2_db`: n=3, missing_rate=0.0, mean=2.923333, min=2.88, max=2.96, tier=continuity-tested
- `voice_quality.raw_h1_h2_db`: n=3, missing_rate=0.0, mean=2.13, min=2.13, max=2.13, tier=continuity-tested
- `voice_quality.h1_a3_db`: n=3, missing_rate=0.0, mean=3.356667, min=1.98, max=4.76, tier=continuity-tested
- `voice_quality.alpha_ratio_db`: n=3, missing_rate=0.0, mean=-7.056667, min=-7.07, max=-7.04, tier=descriptive only
- `voice_quality.hammarberg_index_db`: n=3, missing_rate=0.0, mean=11.4, min=11.37, max=11.42, tier=descriptive only
- `voice_quality.spectral_slope_db_per_oct`: n=3, missing_rate=0.0, mean=-8.443333, min=-9.71, max=-6.99, tier=descriptive only
- `voice_quality.jitter_local_percent`: n=3, missing_rate=0.0, mean=0.013, min=0.001, max=0.028, tier=externally anchored
- `voice_quality.shimmer_local_percent`: n=3, missing_rate=0.0, mean=0.871333, min=0.026, max=1.874, tier=externally anchored

## Voice-Quality Comparator Agreement

- Comparator `voice_quality_offline` rows: 3
- Note: Comparator agreement summarizes offline acoustic references for benchmark rows only; it is not perceptual, diagnostic, pathology, clinical, or outcome validation.
- Statuses: ok=3
- `voice_quality.cpps_db`: n=3, missing_rate=0.0, pass=3, fail=0, unchecked=0, bias=0.123333, mae=0.123333, rmse=0.132288, max_abs=0.19
- `voice_quality.jitter_local_percent`: n=3, missing_rate=0.0, pass=3, fail=0, unchecked=0, bias=-0.002339, mae=0.002339, rmse=0.003053, max_abs=0.00502
- `voice_quality.shimmer_local_percent`: n=3, missing_rate=0.0, pass=3, fail=0, unchecked=0, bias=-0.345411, mae=0.345411, rmse=0.378852, max_abs=0.540749
- Confidence: high=3
- Warnings: Recording lacks high frequencies, which can make resonance measurements less reliable.=3
