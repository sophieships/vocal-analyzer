use core::f64::consts::PI;

use vocal_core::InvalidArgument;
use vocal_core::quality::{
    DEFAULT_PERIODICITY_FLOOR, MIN_QUALITY_WINDOW_S, RealtimeQualityEstimate, estimate_live_quality,
};

const RATE: u32 = 16_000;

fn sine(frequency_hz: f64, amplitude: f64, length: usize) -> Vec<f64> {
    (0..length)
        .map(|index| amplitude * libm::sin(2.0 * PI * frequency_hz * index as f64 / 16_000.0))
        .collect()
}

/// Uniform noise in [-0.5, 0.5) from a 64-bit linear congruential generator.
fn noise(length: usize) -> Vec<f64> {
    let mut state: u64 = 1470;
    (0..length)
        .map(|_| {
            state = state
                .wrapping_mul(6_364_136_223_846_793_005)
                .wrapping_add(1_442_695_040_888_963_407);
            (state >> 11) as f64 / (1u64 << 53) as f64 - 0.5
        })
        .collect()
}

fn quality(samples: &[f64]) -> vocal_core::quality::RealtimeQualityEstimate {
    estimate_live_quality(
        samples,
        RATE,
        MIN_QUALITY_WINDOW_S,
        DEFAULT_PERIODICITY_FLOOR,
    )
    .unwrap()
}

#[test]
fn a_window_shorter_than_80_ms_is_warming_up() {
    let estimate = quality(&sine(220.0, 0.5, 1279));
    assert_eq!(estimate.confidence, "unavailable");
    assert_eq!(estimate.reasons, ["warming_up"]);
    assert_eq!(estimate.periodicity, None);
}

#[test]
fn silence_and_a_constant_offset_are_insufficient_signal() {
    for samples in [vec![0.0; 1920], vec![0.3; 1920]] {
        let estimate = quality(&samples);
        assert_eq!(estimate.reasons, ["insufficient_signal"]);
    }
}

#[test]
fn noise_is_low_snr() {
    let estimate = quality(&noise(1920));
    assert_eq!(
        (estimate.confidence, estimate.reasons),
        ("unavailable", &["low_snr"][..])
    );
}

#[test]
fn a_low_sine_is_periodic_dark_and_falls_with_frequency() {
    let estimate = quality(&sine(220.0, 0.5, 1920));
    assert_eq!(estimate.confidence, "moderate");
    assert_eq!(estimate.reasons, ["live_preview", "experimental"]);
    let periodicity = estimate.periodicity.unwrap();
    assert!(periodicity > 0.9 && periodicity <= 1.0);
    assert_eq!((periodicity * 1000.0).round() / 1000.0, periodicity);
    assert!(estimate.brightness.unwrap() < 0.01);
    assert!(estimate.spectral_slope_db_per_octave.unwrap() < 0.0);
}

#[test]
fn brightness_is_the_power_share_from_2_khz_up() {
    // A 220 Hz tone at 0.5 and a 2.2 kHz partial at 0.1: 0.01 / (0.25 + 0.01) of the power.
    let samples: Vec<f64> = sine(220.0, 0.5, 1920)
        .iter()
        .zip(sine(2_200.0, 0.1, 1920))
        .map(|(low, high)| low + high)
        .collect();
    let brightness = quality(&samples).brightness.unwrap();
    assert!((brightness - 0.0385).abs() < 0.001, "{brightness}");
}

#[test]
fn arguments_are_checked_in_the_reference_order() {
    let samples = sine(220.0, 0.5, 1920);
    let error = |rate, window, floor| estimate_live_quality(&samples, rate, window, floor);
    assert_eq!(
        error(0, f64::NAN, 2.0),
        Err(InvalidArgument("sample_rate_hz must be positive"))
    );
    assert_eq!(
        error(RATE, 0.0, 2.0),
        Err(InvalidArgument("min_window_s must be finite and positive"))
    );
    assert_eq!(
        error(RATE, 0.08, f64::NAN),
        Err(InvalidArgument(
            "periodicity_floor must be between 0.0 and 1.0"
        ))
    );
    assert_eq!(
        estimate_live_quality(&[0.1, f64::INFINITY], RATE, 0.08, 0.25),
        Err(InvalidArgument("samples must be finite"))
    );
}

fn estimate_with(values: [f64; 3]) -> RealtimeQualityEstimate {
    RealtimeQualityEstimate {
        confidence: "moderate",
        reasons: &["experimental"],
        periodicity: Some(values[0]),
        brightness: Some(values[1]),
        spectral_slope_db_per_octave: Some(values[2]),
    }
}

// Each value is a multiple of 1/16, so binary holds it exactly, and it lies half-way
// between two thousandths; Python's round(x, 3) takes the even thousandth.
#[test]
fn rounded_takes_the_even_thousandth_at_each_exact_half_way_point() {
    let down = estimate_with([0.3125, 0.8125, -9.0625]).rounded();
    assert_eq!(
        down,
        RealtimeQualityEstimate {
            confidence: "moderate",
            reasons: &["experimental"],
            periodicity: Some(0.312),
            brightness: Some(0.812),
            spectral_slope_db_per_octave: Some(-9.062),
        }
    );
    let up = estimate_with([0.6875, 0.4375, -9.1875]).rounded();
    assert_eq!(up.periodicity, Some(0.688));
    assert_eq!(up.brightness, Some(0.438));
    assert_eq!(up.spectral_slope_db_per_octave, Some(-9.188));
}

// Each literal is a decimal half-way point that binary cannot hold. Python's round
// rounds the stored value, which lies just above or below the half-way point; NumPy's
// np.round scales by a power of ten, lands on the half-way point and takes the even
// step, the other way.
#[test]
fn rounded_rounds_the_stored_value_where_numpy_rounds_the_other_way() {
    let rounded = estimate_with([
        0.3115,  // 0.3114999999999999... -> 0.311 (NumPy 0.312)
        0.8145,  // 0.81450000000000000177... -> 0.815 (NumPy 0.814)
        -9.0005, // -9.0005000000000006... -> -9.001 (NumPy -9.0)
    ])
    .rounded();
    assert_eq!(rounded.periodicity, Some(0.311));
    assert_eq!(rounded.brightness, Some(0.815));
    assert_eq!(rounded.spectral_slope_db_per_octave, Some(-9.001));
}
