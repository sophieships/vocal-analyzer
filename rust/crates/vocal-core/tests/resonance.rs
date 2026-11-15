mod vowel;

use vocal_core::InvalidArgument;
use vocal_core::resonance::{
    LIVE_RESONANCE_ESTIMATOR, RealtimeResonanceEstimate, ResonanceConfig,
    StreamingResonanceAccumulator, median_resonance_estimate,
};
use vowel::{FORMANTS, RATE, vowel};

fn unavailable(reason: &'static str) -> RealtimeResonanceEstimate {
    RealtimeResonanceEstimate {
        confidence: "unavailable",
        reasons: vec![reason],
        f1_median_hz: None,
        f2_median_hz: None,
        f3_median_hz: None,
        formant_dispersion_hz: None,
    }
}

fn accumulator(config: ResonanceConfig) -> StreamingResonanceAccumulator {
    StreamingResonanceAccumulator::new(RATE, config).unwrap()
}

fn feed(accumulator: &mut StreamingResonanceAccumulator, samples: &[f64]) {
    for chunk in samples.chunks(320) {
        let chunk: Vec<f32> = chunk.iter().map(|&s| s as f32).collect();
        accumulator.add_samples(&chunk, 1e-4).unwrap();
    }
}

#[test]
fn the_estimator_id_is_fixed() {
    assert_eq!(LIVE_RESONANCE_ESTIMATOR, "live_lpc_f1_f3_v1");
}

#[test]
fn medians_round_to_a_tenth_and_dispersion_is_the_slope() {
    let rows = [
        [500.04, 1_500.0, 2_500.0],
        [510.0, 1_490.0, 2_600.0],
        [490.0, 1_510.0, 2_550.0],
    ];
    let estimate = median_resonance_estimate(&rows, 5_500.0, 3);
    assert_eq!(
        estimate,
        RealtimeResonanceEstimate {
            confidence: "low",
            reasons: vec!["experimental", "trailing_window"],
            f1_median_hz: Some(500.0),
            f2_median_hz: Some(1_500.0),
            f3_median_hz: Some(2_550.0),
            // (2550 - 500.04) / 2 = 1024.98.
            formant_dispersion_hz: Some(1_025.0),
        }
    );
}

#[test]
fn an_even_row_count_medians_the_middle_pair() {
    let rows = [
        [400.0, 1_400.0, 2_400.0],
        [500.0, 1_500.0, 2_500.0],
        [600.0, 1_600.0, 2_600.0],
        [700.0, 1_700.0, 2_700.0],
    ];
    let estimate = median_resonance_estimate(&rows, 5_500.0, 3);
    assert_eq!(estimate.f1_median_hz, Some(550.0));
    assert_eq!(estimate.formant_dispersion_hz, Some(1_000.0));
}

#[test]
fn too_few_rows_or_unordered_medians_are_unavailable() {
    let rows = [[500.0, 1_500.0, 2_500.0]; 2];
    assert_eq!(
        median_resonance_estimate(&rows, 5_500.0, 3),
        unavailable("insufficient_voiced_frames")
    );
    for row in [
        [80.0, 1_500.0, 2_500.0],
        [500.0, 500.0, 2_500.0],
        [500.0, 1_500.0, 5_500.0],
    ] {
        assert_eq!(
            median_resonance_estimate(&[row; 3], 5_500.0, 3),
            unavailable("insufficient_signal")
        );
    }
}

#[test]
fn an_empty_accumulator_is_warming_up() {
    let mut empty = accumulator(ResonanceConfig::default());
    assert_eq!(empty.metrics(), unavailable("warming_up"));
    // 20 ms is shorter than one 30 ms frame, so no row exists yet.
    feed(&mut empty, &vowel(320));
    assert_eq!(empty.frame_count(), 0);
    assert_eq!(empty.metrics(), unavailable("warming_up"));
}

#[test]
fn silence_fills_the_window_with_unvoiced_rows() {
    let mut silent = accumulator(ResonanceConfig::default());
    feed(&mut silent, &vec![0.0; 8_000]);
    assert!(silent.frame_count() > 0);
    assert_eq!(silent.metrics(), unavailable("insufficient_voiced_frames"));
}

#[test]
fn a_sustained_vowel_reports_its_formants() {
    let mut live = accumulator(ResonanceConfig::default());
    feed(&mut live, &vowel(8_000));
    let estimate = live.metrics();
    assert_eq!(estimate.confidence, "low");
    assert_eq!(estimate.reasons, vec!["experimental", "trailing_window"]);
    let [f1, f2, f3] = [
        estimate.f1_median_hz,
        estimate.f2_median_hz,
        estimate.f3_median_hz,
    ]
    .map(Option::unwrap);
    // F1 is the synthetic first formant; F2 and F3 are the next accepted poles.
    assert!((f1 - FORMANTS[0].0).abs() < 60.0, "{f1}");
    assert!(f1 < f2 && f2 < f3, "{f1} {f2} {f3}");
    // The slope of three points against 1, 2, 3 is (F3 - F1) / 2, each rounded to 0.1.
    let dispersion = estimate.formant_dispersion_hz.unwrap();
    assert!(
        (dispersion - (f3 - f1) / 2.0).abs() <= 0.1 + 1e-9,
        "{dispersion}"
    );
}

#[test]
fn rows_expire_after_the_window() {
    // Frames every 20 ms; a 310 ms window keeps the newest and the 15 before it.
    let mut live = accumulator(ResonanceConfig {
        window_duration_s: 0.31,
        ..ResonanceConfig::default()
    });
    feed(&mut live, &vec![0.0; 16_000]);
    assert_eq!(live.frame_count(), 16);
}

#[test]
fn arguments_the_reference_rejects_are_rejected() {
    let config = ResonanceConfig::default();
    let rejected = |config: ResonanceConfig| StreamingResonanceAccumulator::new(RATE, config).err();
    assert_eq!(
        StreamingResonanceAccumulator::new(0, config).err(),
        Some(InvalidArgument("sample_rate_hz must be positive"))
    );
    assert_eq!(
        rejected(ResonanceConfig {
            window_duration_s: f64::NAN,
            ..config
        }),
        Some(InvalidArgument(
            "window_duration_s must be finite and positive"
        ))
    );
    assert_eq!(
        rejected(ResonanceConfig {
            formant_ceiling_hz: 0.0,
            ..config
        }),
        Some(InvalidArgument(
            "formant_ceiling_hz must be finite and positive"
        ))
    );
    assert_eq!(
        rejected(ResonanceConfig {
            min_voiced_frames: 0,
            ..config
        }),
        Some(InvalidArgument(
            "min_voiced_frames must be a positive integer"
        ))
    );
    let mut live = accumulator(config);
    assert_eq!(
        live.add_samples(&[0.0], -1.0),
        Err(InvalidArgument("min_rms must be finite and non-negative"))
    );
}

fn estimate_with_medians(values: [f64; 4]) -> RealtimeResonanceEstimate {
    RealtimeResonanceEstimate {
        confidence: "moderate",
        reasons: vec!["experimental", "trailing_window"],
        f1_median_hz: Some(values[0]),
        f2_median_hz: Some(values[1]),
        f3_median_hz: Some(values[2]),
        formant_dispersion_hz: Some(values[3]),
    }
}

// Each value is a multiple of 0.25, so binary holds it exactly, and it lies half-way
// between two tenths; Python's round(x, 1) takes the even tenth.
#[test]
fn rounded_takes_the_even_tenth_at_each_exact_half_way_point() {
    let down = estimate_with_medians([512.25, 1_503.25, 2_500.25, 1_007.25]).rounded();
    assert_eq!(
        down,
        RealtimeResonanceEstimate {
            confidence: "moderate",
            reasons: vec!["experimental", "trailing_window"],
            f1_median_hz: Some(512.2),
            f2_median_hz: Some(1_503.2),
            f3_median_hz: Some(2_500.2),
            formant_dispersion_hz: Some(1_007.2),
        }
    );
    let up = estimate_with_medians([512.75, 1_503.75, 2_500.75, 1_007.75]).rounded();
    assert_eq!(up.f1_median_hz, Some(512.8));
    assert_eq!(up.f2_median_hz, Some(1_503.8));
    assert_eq!(up.f3_median_hz, Some(2_500.8));
    assert_eq!(up.formant_dispersion_hz, Some(1_007.8));
}

// Each literal is a decimal half-way point that binary cannot hold. Python's round
// rounds the stored value, which lies just above or below the half-way point; NumPy's
// np.round scales by a power of ten, lands on the half-way point and takes the even
// step, the other way.
#[test]
fn rounded_rounds_the_stored_value_where_numpy_rounds_the_other_way() {
    let rounded = estimate_with_medians([
        511.95,   // 511.94999999999998... -> 511.9 (NumPy 512.0)
        1_503.35, // 1503.3499999999999... -> 1503.3 (NumPy 1503.4)
        2_500.05, // 2500.0500000000001... -> 2500.1 (NumPy 2500.0)
        1_007.15, // 1007.1499999999999... -> 1007.1 (NumPy 1007.2)
    ])
    .rounded();
    assert_eq!(rounded.f1_median_hz, Some(511.9));
    assert_eq!(rounded.f2_median_hz, Some(1_503.3));
    assert_eq!(rounded.f3_median_hz, Some(2_500.1));
    assert_eq!(rounded.formant_dispersion_hz, Some(1_007.1));
}

#[test]
fn rounded_keeps_an_unavailable_estimate() {
    assert_eq!(
        unavailable("warming_up").rounded(),
        unavailable("warming_up")
    );
}
