use vocal_core::rounding::{numpy_round, python_round, round_to_int};

#[test]
fn python_round_rounds_the_stored_binary_value_ties_to_even() {
    // 0.125 is exact, a tie, so it goes to the even digit; 2.675 is stored below the tie.
    assert_eq!(python_round(0.125, 2), 0.12);
    assert_eq!(python_round(0.375, 2), 0.38);
    assert_eq!(python_round(2.675, 2), 2.67);
    assert_eq!(python_round(-0.05, 1), -0.1);
    assert!(python_round(-0.04, 1).is_sign_negative());
    assert!(python_round(f64::NAN, 1).is_nan());
    assert_eq!(python_round(f64::INFINITY, 3), f64::INFINITY);
}

#[test]
fn numpy_round_scales_rounds_and_divides() {
    // 2.675 * 100 rounds up to 267.5 in float64, a tie that goes to 268.
    assert_eq!(numpy_round(2.675, 2), 2.68);
    assert_eq!(numpy_round(0.125, 2), 0.12);
    assert_eq!(numpy_round(1250.0, -2), 1200.0);
}

#[test]
fn round_to_int_breaks_ties_to_even_and_rejects_non_finite_values() {
    assert_eq!(round_to_int(2.5), Ok(2));
    assert_eq!(round_to_int(3.5), Ok(4));
    assert_eq!(round_to_int(-0.5), Ok(0));
    // 0.025 * 44100 is 1102.5 in float64: the sibilant frame at 44.1 kHz has 1102 samples.
    assert_eq!(round_to_int(0.025 * 44_100.0), Ok(1102));
    assert!(round_to_int(f64::NAN).is_err());
    assert!(round_to_int(f64::NEG_INFINITY).is_err());
}
