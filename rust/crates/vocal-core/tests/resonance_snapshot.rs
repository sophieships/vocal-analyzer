use vocal_core::resonance_scale::{MAX_HARMONICS, N_BINS, du, u0};
use vocal_core::resonance_snapshot::{
    PeakHarmonics, PersonalSnapshot, SnapshotAblation, SnapshotCalibrator, match_harmonics,
    match_harmonics_with,
};

fn peaks(bins: [usize; 6], levels: [f64; 6]) -> PeakHarmonics {
    let mut obs = PeakHarmonics {
        f0_hz: 160.0,
        count: bins.len(),
        u_log_hz: [0.0; MAX_HARMONICS],
        level_db: [0.0; MAX_HARMONICS],
    };
    for (i, bin) in bins.into_iter().enumerate() {
        obs.u_log_hz[i] = u0() + du() * bin as f64;
        obs.level_db[i] = levels[i];
    }
    obs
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
    for _ in 0..5 {
        cal.add_harmonics_with(&obs, ablation);
    }
    let snapshot = cal.finish().unwrap();
    assert!((snapshot.grid_db[48] - 1.0).abs() < 1e-10);
    assert!((snapshot.grid_db[288] + 60.0).abs() < 1e-10);
}

#[test]
fn a_gap_in_support_at_one_shift_excludes_that_peak_from_every_candidate() {
    let bins = [48, 88, 128, 168, 208, 248];
    let obs = peaks(bins, [-5.0, -20.0, -3.0, -7.0, -10.0, -9.0]);
    let mut snapshot = PersonalSnapshot {
        grid_db: Box::new([0.0; N_BINS]),
        dist_bins: Box::new([0.0; N_BINS]),
        f0_min_hz: 160.0,
        f0_max_hz: 160.0,
        frame_count: 5,
        coverage_below_2500_hz: 1.0,
    };
    for (i, bin) in bins.into_iter().enumerate() {
        snapshot.grid_db[bin] = obs.level_db[i];
        snapshot.grid_db[bin - 10] = obs.level_db[i] * 0.5;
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
}
