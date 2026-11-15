use vocal_core::pitch::{PITCH_PREVIEW_SOURCE, PitchEstimate};
use vocal_core::rolling_stats::{RealtimeRollingMetrics, RollingPitchStats, confidence_label};

fn estimate(f0_hz: Option<f64>, voiced: bool, prior_override: bool) -> PitchEstimate {
    PitchEstimate {
        f0_hz,
        confidence: 0.9,
        voiced,
        window_duration_s: 0.08,
        source: PITCH_PREVIEW_SOURCE,
        prior_override,
    }
}

fn voiced(f0_hz: f64) -> PitchEstimate {
    estimate(Some(f0_hz), true, false)
}

fn stats() -> RollingPitchStats {
    RollingPitchStats::new(2.0, 3).unwrap()
}

#[test]
fn an_empty_window_is_warming_up() {
    let metrics = stats().rolling_metrics();
    assert_eq!(metrics.confidence, "unavailable");
    assert_eq!(metrics.reasons, ["warming_up"]);
    assert_eq!(metrics.percentage_voiced, None);
}

#[test]
fn three_octave_steps_summarize_by_hand() {
    let mut stats = stats();
    for (index, f0) in [100.0, 200.0, 400.0].into_iter().enumerate() {
        stats.add(index as f64 * 0.02, &voiced(f0)).unwrap();
    }
    let metrics = stats.rolling_metrics();
    assert_eq!(metrics.confidence, "high");
    assert_eq!(metrics.reasons, ["trailing_window"]);
    assert_eq!(metrics.median_f0_hz, Some(200.0));
    // Linear percentiles over [100, 200, 400] at indices 0.1, 0.5, 1.5 and 1.9.
    assert_eq!(metrics.p5_f0_hz, Some(110.0));
    assert_eq!(metrics.p25_f0_hz, Some(150.0));
    assert_eq!(metrics.p75_f0_hz, Some(300.0));
    assert_eq!(metrics.p95_f0_hz, Some(380.0));
    assert_eq!(metrics.iqr_f0_hz, Some(150.0));
    // -12, 0 and +12 semitones: sqrt(96) = 9.798.
    assert_eq!(metrics.std_dev_semitones, Some(9.8));
    // std 124.72 over mean 233.33.
    assert_eq!(metrics.pitch_dynamism_quotient, Some(0.535));
    assert_eq!(metrics.percentage_voiced, Some(1.0));
}

// Two frames at 110 Hz and two at 210 Hz: mean 160, population std 50, so the quotient
// is 50 / 160 = 0.3125 exactly, half-way between two thousandths. Python's round(x, 3)
// takes the even one.
#[test]
fn pitch_dynamism_publishes_an_exact_half_way_quotient_at_the_even_thousandth() {
    let mut stats = stats();
    for (index, f0) in [110.0, 110.0, 210.0, 210.0].into_iter().enumerate() {
        stats.add(index as f64 * 0.02, &voiced(f0)).unwrap();
    }
    assert_eq!(
        stats.rolling_metrics_unrounded().pitch_dynamism_quotient,
        Some(0.3125)
    );
    assert_eq!(stats.rolling_metrics().pitch_dynamism_quotient, Some(0.312));
}

#[test]
fn a_frame_exactly_one_window_old_stays_and_an_older_one_expires() {
    let mut stats = stats();
    stats.add(0.0, &voiced(200.0)).unwrap();
    stats.add(2.0, &voiced(200.0)).unwrap();
    assert_eq!(stats.rolling_frame_count(), 2);
    stats.add(2.0001, &voiced(200.0)).unwrap();
    assert_eq!(stats.rolling_frame_count(), 2);
}

#[test]
fn prior_overrides_count_as_voiced_but_leave_the_distribution() {
    let mut stats = stats();
    stats.add(0.00, &voiced(200.0)).unwrap();
    stats.add(0.02, &voiced(200.0)).unwrap();
    stats.add(0.04, &estimate(Some(400.0), true, true)).unwrap();
    stats.add(0.06, &voiced(200.0)).unwrap();
    let metrics = stats.rolling_metrics();
    assert_eq!(metrics.p95_f0_hz, Some(200.0));
    assert_eq!(metrics.percentage_voiced, Some(1.0));
    // Three of four frames are eligible voiced: 0.75 with a 0.9 mean confidence.
    assert_eq!(metrics.confidence, "high");
}

#[test]
fn too_few_voiced_frames_report_the_voiced_fraction_only() {
    let mut stats = stats();
    stats.add(0.00, &voiced(200.0)).unwrap();
    stats
        .add(0.02, &estimate(Some(220.0), false, false))
        .unwrap();
    stats.add(0.04, &estimate(None, true, false)).unwrap();
    let metrics = stats.rolling_metrics();
    assert_eq!(metrics.reasons, ["insufficient_voiced_frames"]);
    assert_eq!(metrics.percentage_voiced, Some(0.667));
    assert_eq!(metrics.median_f0_hz, None);
}

#[test]
fn invalid_frames_are_rejected_without_changing_the_window() {
    let mut stats = stats();
    stats.add(1.0, &voiced(200.0)).unwrap();
    let low_confidence = PitchEstimate {
        confidence: 1.5,
        ..voiced(200.0)
    };
    assert_eq!(
        stats.add(1.1, &low_confidence).unwrap_err().0,
        "confidence must be between 0.0 and 1.0"
    );
    assert_eq!(
        stats.add(1.1, &voiced(-1.0)).unwrap_err().0,
        "f0_hz must be finite and positive"
    );
    assert_eq!(
        stats.add(0.5, &voiced(200.0)).unwrap_err().0,
        "timestamp_s must be monotonic"
    );
    assert_eq!(stats.rolling_frame_count(), 1);
    assert!(RollingPitchStats::new(0.0, 3).is_err());
    assert!(RollingPitchStats::new(2.0, 0).is_err());
}

#[test]
fn confidence_labels_switch_at_their_thresholds() {
    assert_eq!(confidence_label(0.75, &[0.70]), "high");
    assert_eq!(confidence_label(0.75, &[0.69]), "moderate");
    assert_eq!(confidence_label(0.40, &[0.45]), "moderate");
    assert_eq!(confidence_label(0.39, &[0.90]), "low");
    assert_eq!(confidence_label(1.0, &[]), "low");
}
