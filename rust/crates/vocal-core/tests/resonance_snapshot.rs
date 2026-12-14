use vocal_core::resonance_scale::{MAX_HARMONICS, N_BINS, du, u0};
use vocal_core::resonance_snapshot::calibration::{CalibrationError, SnapshotCalibrator};
use vocal_core::resonance_snapshot::{
    PeakHarmonics, PersonalSnapshot, SnapshotAblation, extract_peak_snapped_harmonics,
    match_harmonics, match_harmonics_with,
};

fn peaks(bins: [usize; 6], levels: [f64; 6]) -> PeakHarmonics {
    let peaks = std::array::from_fn::<_, 6, _>(|i| (u0() + du() * bins[i] as f64, levels[i]));
    PeakHarmonics::from_peaks(160.0, &peaks).unwrap()
}

#[test]
fn frame_and_calibration_limits_preserve_complete_observations() {
    let peaks = [(5.5, -8.0); MAX_HARMONICS + 1];
    assert!(PeakHarmonics::from_peaks(160.0, &[]).is_none());
    assert!(PeakHarmonics::from_peaks(160.0, &peaks).is_none());
    assert!(PeakHarmonics::from_peaks(160.0, &peaks[..5]).is_none());
    assert!(PeakHarmonics::from_peaks(f64::NAN, &peaks[..6]).is_none());
    assert!(PeakHarmonics::from_peaks(160.0, &[(5.5, f64::INFINITY); 6]).is_none());
    let full = PeakHarmonics::from_peaks(160.0, &peaks[..MAX_HARMONICS]).unwrap();
    let half = PeakHarmonics::from_peaks(180.0, &peaks[..32]).unwrap();
    let mut cal = SnapshotCalibrator::default();
    for _ in 0..188 {
        cal.add_harmonics(&full);
    }
    assert_eq!(cal.frame_count(), 187);
    cal.add_harmonics(&half);
    cal.add_harmonics(&full);
    let snapshot = cal.finish().unwrap();
    assert_eq!(snapshot.frame_count, 188);
    assert_eq!(snapshot.f0_min_hz, 160.0);
    assert_eq!(snapshot.f0_max_hz, 180.0);
}

#[test]
fn harmonic_window_requires_a_complete_frame_even_at_an_overflowing_center() {
    let audio = [0.0; 800];
    assert!(extract_peak_snapped_harmonics(&audio, 16000.0, 400, 80.0).is_some());
    assert!(extract_peak_snapped_harmonics(&audio, 16000.0, 401, 80.0).is_none());
    assert!(extract_peak_snapped_harmonics(&audio, 16000.0, usize::MAX, 80.0).is_none());
    assert!(extract_peak_snapped_harmonics(&[0.0; 2400], 48000.0, 1200, 80.0).is_none());
}

#[test]
fn weighted_calibration_fits_only_the_matching_band() {
    // The first five peaks have zero 1/f-weighted slope and mean level -10 dB.
    // The 5120 Hz peak should keep its residual without pulling the fitted slope down.
    let obs = peaks(
        [48, 96, 144, 192, 240, 288],
        [-9.0, -14.0, -6.0, -10.0, -10.0, -70.0],
    );
    let mut cal = SnapshotCalibrator::new();
    let ablation = SnapshotAblation {
        weighted_tilt: true,
        ..Default::default()
    };
    for _ in 0..4 {
        cal.add_harmonics_with(&obs, ablation);
    }
    assert_eq!(
        cal.finish().unwrap_err(),
        CalibrationError::InsufficientVoicedFrames
    );
    cal.add_harmonics_with(&obs, ablation);
    let snapshot = cal.finish().unwrap();
    assert!((snapshot.grid_db[48] - 1.0).abs() < 1e-10);
    assert!((snapshot.grid_db[288] + 60.0).abs() < 1e-10);
}

#[test]
fn a_gap_in_support_at_one_shift_excludes_that_peak_from_every_candidate() {
    let bins = [48, 88, 128, 168, 208, 248];
    let levels = [-5.0, -20.0, -3.0, -7.0, -10.0, -9.0];
    let obs = peaks(bins, levels);
    let mut snapshot = PersonalSnapshot {
        grid_db: Box::new([0.0; N_BINS]),
        dist_bins: Box::new([0.0; N_BINS]),
        f0_min_hz: 160.0,
        f0_max_hz: 160.0,
        frame_count: 5,
        coverage_below_2500_hz: 1.0,
    };
    for (i, bin) in bins.into_iter().enumerate() {
        snapshot.grid_db[bin] = levels[i];
        snapshot.grid_db[bin - 10] = levels[i] * 0.5;
    }
    snapshot.dist_bins[58] = 3.0;
    let reference = match_harmonics(&obs, &snapshot);
    assert_eq!(reference.shift_pct, Some(0.0));
    assert_eq!(reference.supported_harmonics, 6);
    let ablation = SnapshotAblation {
        common_support: true,
        ..Default::default()
    };
    let (result, gap) = match_harmonics_with(&obs, &snapshot, ablation);
    assert_eq!(result.supported_harmonics, 5);
    assert_eq!(result.shift_pct, Some(0.0));
    assert!((gap.unwrap() - 2.96986836).abs() < 1e-7);

    snapshot.dist_bins.fill(3.0);
    let withheld = match_harmonics(&obs, &snapshot);
    assert_eq!(withheld.reason, Some("insufficient_baseline_support"));
    assert_eq!(withheld.shift_pct, None);
}
