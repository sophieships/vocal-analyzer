use vocal_core::pitch::{PITCH_PREVIEW_SOURCE, PitchEstimate};
use vocal_core::rolling_stats::{
    PitchFrame, RealtimeRollingMetrics, RollingPitchStats, confidence_label, summarize_frames,
};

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
fn zero_required_frames_cannot_supply_a_pitch_distribution_from_silence() {
    let silence = PitchFrame {
        timestamp_s: 0.0,
        f0_hz: None,
        voiced: false,
        confidence: 0.9,
        window_duration_s: 0.08,
        ambiguous: false,
    };
    let metrics = summarize_frames(&[silence], 2.0, 0, "trailing_window");
    assert_eq!(metrics.reasons, ["insufficient_voiced_frames"]);
    assert_eq!(metrics.percentage_voiced, Some(0.0));
    assert_eq!(metrics.median_f0_hz, None);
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

fn metrics_with(values: [f64; 9]) -> RealtimeRollingMetrics {
    RealtimeRollingMetrics {
        window_duration_s: 2.0,
        confidence: "high",
        reasons: vec!["trailing_window"],
        median_f0_hz: Some(values[0]),
        p5_f0_hz: Some(values[1]),
        p25_f0_hz: Some(values[2]),
        p75_f0_hz: Some(values[3]),
        p95_f0_hz: Some(values[4]),
        iqr_f0_hz: Some(values[5]),
        std_dev_semitones: Some(values[6]),
        pitch_dynamism_quotient: Some(values[7]),
        percentage_voiced: Some(values[8]),
    }
}

// Each value is a multiple of 1/16, so binary holds it exactly, and it lies half-way
// between two tenths (the frequencies), two hundredths (std_dev_semitones) or two
// thousandths (the rest); Python's round takes the even one.
#[test]
fn rounded_takes_the_even_step_at_each_exact_half_way_point() {
    let down = metrics_with([
        200.25, 110.25, 150.25, 300.25, 380.25, 149.25, 9.125, 0.3125, 0.5625,
    ])
    .rounded();
    assert_eq!(
        down,
        RealtimeRollingMetrics {
            window_duration_s: 2.0,
            confidence: "high",
            reasons: vec!["trailing_window"],
            median_f0_hz: Some(200.2),
            p5_f0_hz: Some(110.2),
            p25_f0_hz: Some(150.2),
            p75_f0_hz: Some(300.2),
            p95_f0_hz: Some(380.2),
            iqr_f0_hz: Some(149.2),
            std_dev_semitones: Some(9.12),
            pitch_dynamism_quotient: Some(0.312),
            percentage_voiced: Some(0.562),
        }
    );
    let up = metrics_with([
        200.75, 110.75, 150.75, 300.75, 380.75, 149.75, 9.375, 0.6875, 0.4375,
    ])
    .rounded();
    assert_eq!(up.median_f0_hz, Some(200.8));
    assert_eq!(up.p5_f0_hz, Some(110.8));
    assert_eq!(up.p25_f0_hz, Some(150.8));
    assert_eq!(up.p75_f0_hz, Some(300.8));
    assert_eq!(up.p95_f0_hz, Some(380.8));
    assert_eq!(up.iqr_f0_hz, Some(149.8));
    assert_eq!(up.std_dev_semitones, Some(9.38));
    assert_eq!(up.pitch_dynamism_quotient, Some(0.688));
    assert_eq!(up.percentage_voiced, Some(0.438));
}

// Each literal is a decimal half-way point that binary cannot hold. Python's round
// rounds the stored value, which lies just above or below the half-way point; NumPy's
// np.round scales by a power of ten, lands on the half-way point and takes the even
// step, the other way.
#[test]
fn rounded_rounds_the_stored_value_where_numpy_rounds_the_other_way() {
    let rounded = metrics_with([
        200.05, // 200.05000000000001... -> 200.1 (NumPy 200.0)
        110.35, // 110.34999999999999... -> 110.3 (NumPy 110.4)
        150.35, // 150.34999999999999... -> 150.3 (NumPy 150.4)
        300.15, // 300.14999999999997... -> 300.1 (NumPy 300.2)
        380.05, // 380.05000000000001... -> 380.1 (NumPy 380.0)
        149.95, // 149.94999999999998... -> 149.9 (NumPy 150.0)
        9.795,  // 9.7949999999999999... -> 9.79 (NumPy 9.8)
        0.5355, // 0.5354999999999999... -> 0.535 (NumPy 0.536)
        0.6675, // 0.6674999999999999... -> 0.667 (NumPy 0.668)
    ])
    .rounded();
    assert_eq!(rounded.median_f0_hz, Some(200.1));
    assert_eq!(rounded.p5_f0_hz, Some(110.3));
    assert_eq!(rounded.p25_f0_hz, Some(150.3));
    assert_eq!(rounded.p75_f0_hz, Some(300.1));
    assert_eq!(rounded.p95_f0_hz, Some(380.1));
    assert_eq!(rounded.iqr_f0_hz, Some(149.9));
    assert_eq!(rounded.std_dev_semitones, Some(9.79));
    assert_eq!(rounded.pitch_dynamism_quotient, Some(0.535));
    assert_eq!(rounded.percentage_voiced, Some(0.667));
}
