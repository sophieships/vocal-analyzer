# Validation Report

- Suite: public-seed
- Run directory: `benchmarks/.artifacts/runs/20260508T200502Z-d9fd9ed`
- Timestamp: 2026-05-08T20:05:02.959508+00:00
- Git SHA: d9fd9ede145c80161429f722da1c27e4e0c8708c
- License lane: public-extended
- Comparison status: compared
- Validation boundary: Acoustic benchmark evidence only. These reports do not claim perceptual, listener, gender-classification, or clinical validation.

## Counts

- Result rows: 69
- Run failures: 0
- Comparison failures: 0
- Comparison warnings: 4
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
- No clinical diagnosis, screening, or treatment guidance claim.
- No speaker-verification or identity-validation claim.
- No accent, dialect, language, device, or population robustness claim beyond the tested rows.

## Corpus Provenance

- `cmu_bdl`: LicenseRef-CMU-ARCTIC; redistribution=free; url=https://sourceforge.net/projects/o-milo/files/Omilo/linux/voices/cmu_us_bdl_arctic-0.95-release.tar.bz2/download
- `cmu_clb`: LicenseRef-CMU-ARCTIC; redistribution=free; url=https://sourceforge.net/projects/o-milo/files/Omilo/linux/voices/cmu_us_clb_arctic-0.95-release.tar.bz2/download
- `cmu_rms`: LicenseRef-CMU-ARCTIC; redistribution=free; url=https://sourceforge.net/projects/o-milo/files/Omilo/linux/voices/cmu_us_rms_arctic-0.95-release.tar.bz2/download
- `cmu_slt`: LicenseRef-CMU-ARCTIC; redistribution=free; url=https://sourceforge.net/projects/o-milo/files/Omilo/linux/voices/cmu_us_slt_arctic-0.95-release.tar.bz2/download
- `emov_bea_amused`: CC-BY-NC-SA-4.0; redistribution=non_commercial; url=https://www.openslr.org/resources/115/bea_Amused.tar.gz
- `emov_bea_anger`: CC-BY-NC-SA-4.0; redistribution=non_commercial; url=https://www.openslr.org/resources/115/bea_Angry.tar.gz
- `emov_bea_neutral`: CC-BY-NC-SA-4.0; redistribution=non_commercial; url=https://www.openslr.org/resources/115/bea_Neutral.tar.gz
- `emov_jenie_amused`: CC-BY-NC-SA-4.0; redistribution=non_commercial; url=https://www.openslr.org/resources/115/jenie_Amused.tar.gz
- `emov_jenie_anger`: CC-BY-NC-SA-4.0; redistribution=non_commercial; url=https://www.openslr.org/resources/115/jenie_Angry.tar.gz
- `emov_jenie_neutral`: CC-BY-NC-SA-4.0; redistribution=non_commercial; url=https://www.openslr.org/resources/115/jenie_Neutral.tar.gz
- `emov_josh_amused`: CC-BY-NC-SA-4.0; redistribution=non_commercial; url=https://www.openslr.org/resources/115/josh_Amused.tar.gz
- `emov_josh_neutral`: CC-BY-NC-SA-4.0; redistribution=non_commercial; url=https://www.openslr.org/resources/115/josh_Neutral.tar.gz
- `emov_sam_amused`: CC-BY-NC-SA-4.0; redistribution=non_commercial; url=https://www.openslr.org/resources/115/sam_Amused.tar.gz
- `emov_sam_anger`: CC-BY-NC-SA-4.0; redistribution=non_commercial; url=https://www.openslr.org/resources/115/sam_Angry.tar.gz
- `emov_sam_neutral`: CC-BY-NC-SA-4.0; redistribution=non_commercial; url=https://www.openslr.org/resources/115/sam_Neutral.tar.gz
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
- `voice_quality.raw_h1_h2_db`: continuity-tested
- `voice_quality.residual_h1_db`: continuity-tested
- `voice_quality.spectral_slope_db_per_oct`: descriptive only

## Entry Boundaries

- None

## Warning Expectations

- Checked rows: 19
- Passing rows: 19
- Missing reasons: 0
- Unexpected reasons: 0
- Expected reasons: clipping_detected=3, heuristic_detector=17, high_f0_burg_instability=1, high_f0_suppression=10, insufficient_data=1, low_snr=3, no_sibilant_detected=1, sample_rate_below_16khz=1, sibilant_low_coverage=11, speaker_similarity_disabled=19
