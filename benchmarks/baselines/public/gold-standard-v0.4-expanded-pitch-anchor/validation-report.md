# Validation Report

- Suite: gold-standard
- Run directory: `~/repos/vocal-analyzer/benchmarks/.artifacts/runs/20260507T202648Z-a9a6a7e`
- Timestamp: 2026-05-07T20:26:48.989807+00:00
- Git SHA: a9a6a7e04eb9e153cf9443e232ccaf06137a5b63
- License lane: gold-standard
- Comparison status: compared
- Validation boundary: Acoustic benchmark evidence only. These reports do not claim perceptual, listener, gender-classification, or clinical validation.

## Counts

- Result rows: 34
- Run failures: 0
- Comparison failures: 0
- Comparison warnings: 0
- Comparison info: 0

## Corpus Provenance

- `ptdb_tug_speech_data`: ODbL-1.0; redistribution=attribution; url=https://www2.spsc.tugraz.at/databases/PTDB-TUG/SPEECH%20DATA
- `spaa_vowels`: CC-BY-4.0; redistribution=attribution; url=https://zenodo.org/api/records/17611711/files/SpAA-LAB/Vowels-Recordings-vowels.zip/content

## Expected-Value Deviations

- None

## Baseline Drift

- None

## Evidence Tiers

- `audio_info.duration_seconds`: descriptive only
- `audio_info.estimated_snr_db`: descriptive only
- `audio_info.num_channels`: descriptive only
- `audio_info.sample_rate`: descriptive only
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
- `formants.per_vowel.evidence.mean_stability`: descriptive only
- `formants.per_vowel.evidence.segment_count`: descriptive only
- `formants.per_vowel.evidence.vowel_class_count`: descriptive only
- `formants.vtl_cm`: continuity-tested
- `formants.whole_recording.f1_median`: externally anchored
- `formants.whole_recording.f2_median`: externally anchored
- `formants.whole_recording.f3_median`: externally anchored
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
- `pitch.mean`: externally anchored
- `pitch.median`: externally anchored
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
- `spectral_tilt`: descriptive only
- `voice_quality.alpha_ratio_db`: descriptive only
- `voice_quality.corrected_h1_h2_db`: continuity-tested
- `voice_quality.cpps_db`: continuity-tested
- `voice_quality.h1_a3_db`: continuity-tested
- `voice_quality.hammarberg_index_db`: descriptive only
- `voice_quality.raw_h1_h2_db`: continuity-tested
- `voice_quality.residual_h1_db`: continuity-tested
- `voice_quality.spectral_slope_db_per_oct`: descriptive only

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
