use vocal_core::levels::{
    DBFS_FLOOR_DB, DEFAULT_CLIPPING_THRESHOLD, DEFAULT_SILENCE_RMS, amplitude_to_dbfs,
    compute_level_metrics,
};

fn levels(samples: &[f32]) -> vocal_core::levels::LevelMetrics {
    compute_level_metrics(samples, DEFAULT_SILENCE_RMS, DEFAULT_CLIPPING_THRESHOLD).unwrap()
}

#[test]
fn a_half_scale_square_wave_reads_minus_six_dbfs() {
    let metrics = levels(&[0.5, -0.5, 0.5, -0.5]);
    assert_eq!(
        (metrics.sample_count, metrics.rms, metrics.peak),
        (4, 0.5, 0.5)
    );
    let expected = 20.0 * -core::f64::consts::LOG10_2;
    assert!((metrics.rms_dbfs.unwrap() - expected).abs() < 1e-12);
    assert_eq!(metrics.rms_dbfs, metrics.peak_dbfs);
    assert_eq!(metrics.clipping_fraction, 0.0);
    assert!(!metrics.is_silence);
}

#[test]
fn clipping_compares_in_float32() {
    // 0.7 rounds down to float32 0.699999988..., so a sample at that float32 value clips
    // at threshold 0.7 in float32 although it is below 0.7 in float64.
    let metrics = compute_level_metrics(&[0.7, 0.1], DEFAULT_SILENCE_RMS, 0.7).unwrap();
    assert_eq!(metrics.clipping_fraction, 0.5);
}

#[test]
fn quiet_and_empty_input_is_silence_without_dbfs() {
    let quiet = levels(&[1e-5, -1e-5]);
    assert!(quiet.is_silence && quiet.rms_dbfs.is_none() && quiet.peak_dbfs.is_some());
    let empty = levels(&[]);
    assert!(empty.is_silence && empty.peak_dbfs.is_none() && empty.sample_count == 0);
}

#[test]
fn amplitude_to_dbfs_clamps_to_the_floor() {
    assert_eq!(amplitude_to_dbfs(1e-9, DBFS_FLOOR_DB), Some(-120.0));
    assert_eq!(amplitude_to_dbfs(0.0, DBFS_FLOOR_DB), None);
    assert_eq!(amplitude_to_dbfs(1.0, DBFS_FLOOR_DB), Some(0.0));
}

#[test]
fn invalid_thresholds_and_samples_are_rejected() {
    assert!(compute_level_metrics(&[0.1], -1.0, 0.5).is_err());
    assert!(compute_level_metrics(&[0.1], 0.0, 0.0).is_err());
    assert!(compute_level_metrics(&[0.1], 0.0, 1.5).is_err());
    assert!(compute_level_metrics(&[f32::NAN], 0.0, 0.5).is_err());
}
