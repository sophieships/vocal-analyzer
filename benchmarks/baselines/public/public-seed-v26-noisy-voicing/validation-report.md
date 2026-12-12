# Validation Report

- Suite: public-seed
- Run directory: `benchmarks/.artifacts/runs/20261212T083529Z-13b5f4465`
- Timestamp: 2026-12-12T08:35:29.078622+00:00
- Git SHA: 13b5f4465a30c4df4bbbfe7217432350d3bbb9a9
- License lane: public-extended
- Comparison status: compared
- Validation boundary: Acoustic benchmark evidence only. These reports do not claim perceptual, listener, gender-classification, pathology, diagnostic, clinical, or outcome validation.

## Counts

- Result rows: 73
- Run failures: 0
- Comparison failures: 0
- Comparison warnings: 6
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
- `cmu_clb`: LicenseRef-CMU-ARCTIC; redistribution=free; url=https://sourceforge.net/projects/o-milo/files/Omilo/linux/voices/cmu_us_clb_arctic-0.95-release.tar.bz2/download
- `cmu_rms`: LicenseRef-CMU-ARCTIC; redistribution=free; url=https://sourceforge.net/projects/o-milo/files/Omilo/linux/voices/cmu_us_rms_arctic-0.95-release.tar.bz2/download
- `cmu_slt`: LicenseRef-CMU-ARCTIC; redistribution=free; url=https://sourceforge.net/projects/o-milo/files/Omilo/linux/voices/cmu_us_slt_arctic-0.95-release.tar.bz2/download
- `emov_bea_amused`: LicenseRef-EmoV-DB; redistribution=non_commercial; url=https://www.openslr.org/resources/115/bea_Amused.tar.gz
- `emov_bea_anger`: LicenseRef-EmoV-DB; redistribution=non_commercial; url=https://www.openslr.org/resources/115/bea_Angry.tar.gz
- `emov_bea_neutral`: LicenseRef-EmoV-DB; redistribution=non_commercial; url=https://www.openslr.org/resources/115/bea_Neutral.tar.gz
- `emov_jenie_amused`: LicenseRef-EmoV-DB; redistribution=non_commercial; url=https://www.openslr.org/resources/115/jenie_Amused.tar.gz
- `emov_jenie_anger`: LicenseRef-EmoV-DB; redistribution=non_commercial; url=https://www.openslr.org/resources/115/jenie_Angry.tar.gz
- `emov_jenie_neutral`: LicenseRef-EmoV-DB; redistribution=non_commercial; url=https://www.openslr.org/resources/115/jenie_Neutral.tar.gz
- `emov_josh_amused`: LicenseRef-EmoV-DB; redistribution=non_commercial; url=https://www.openslr.org/resources/115/josh_Amused.tar.gz
- `emov_josh_neutral`: LicenseRef-EmoV-DB; redistribution=non_commercial; url=https://www.openslr.org/resources/115/josh_Neutral.tar.gz
- `emov_sam_amused`: LicenseRef-EmoV-DB; redistribution=non_commercial; url=https://www.openslr.org/resources/115/sam_Amused.tar.gz
- `emov_sam_anger`: LicenseRef-EmoV-DB; redistribution=non_commercial; url=https://www.openslr.org/resources/115/sam_Angry.tar.gz
- `emov_sam_neutral`: LicenseRef-EmoV-DB; redistribution=non_commercial; url=https://www.openslr.org/resources/115/sam_Neutral.tar.gz
- `ravdess_speech`: CC-BY-NC-SA-4.0; redistribution=non_commercial; url=https://zenodo.org/records/1188976/files/Audio_Speech_Actors_01-24.zip?download=1
- `thorsten_2021_02`: CC0-1.0; redistribution=free; url=https://datasets-server.huggingface.co/rows?dataset=Thorsten-Voice%2FTV-44kHz-Full&config=TV-2021.02-Neutral&split=train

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
- `sibilants.wide_band.band_high_hz`: descriptive only
- `sibilants.wide_band.band_low_hz`: descriptive only
- `sibilants.wide_band.center_of_gravity_hz`: descriptive only
- `sibilants.wide_band.kurtosis`: descriptive only
- `sibilants.wide_band.skewness`: descriptive only
- `sibilants.wide_band.spread_hz`: descriptive only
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

- None

## Warning Expectations

- Checked rows: 23
- Passing rows: 23
- Missing reasons: 0
- Unexpected reasons: 0
- Expected reasons: clipping_detected=3, heuristic_detector=21, high_f0_burg_instability=1, high_f0_suppression=11, incompatible_model=23, insufficient_data=1, low_snr=3, no_sibilant_detected=1, sample_rate_below_16khz=1, sibilant_low_coverage=13, speaker_similarity_disabled=23, too_few_voiced_frames=22

## Synthetic Stressor Aggregates

- Rows: 23
- Note: Synthetic stressor aggregates describe constructed recording transforms against included clean source rows; they are not universal device, room, codec, or population robustness evidence.
- `channel_layout`: rows=2, warning_recall=1.0, warning_precision=1.0, missing_rate=0.0, downgrade_rate=0.444444, clean_matched_rows=2
- `clipping`: rows=3, warning_recall=1.0, warning_precision=1.0, missing_rate=0.0, downgrade_rate=0.777778, clean_matched_rows=3
- `codec_transcode`: rows=5, warning_recall=1.0, warning_precision=1.0, missing_rate=0.0, downgrade_rate=0.666667, clean_matched_rows=5
- `duration`: rows=2, warning_recall=1.0, warning_precision=1.0, missing_rate=0.0, downgrade_rate=0.666667, clean_matched_rows=2
- `high_f0_source_filter`: rows=3, warning_recall=1.0, warning_precision=1.0, missing_rate=0.0, downgrade_rate=0.62963, clean_matched_rows=3
- `noise`: rows=3, warning_recall=1.0, warning_precision=1.0, missing_rate=0.040404, downgrade_rate=0.777778, clean_matched_rows=3
- `room_response`: rows=2, warning_recall=1.0, warning_precision=1.0, missing_rate=0.0, downgrade_rate=0.444444, clean_matched_rows=2
- `sample_rate`: rows=3, warning_recall=1.0, warning_precision=1.0, missing_rate=0.191919, downgrade_rate=0.703704, clean_matched_rows=3
