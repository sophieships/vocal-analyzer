use vocal_core::numeric::{blackman, sinc, sum};

#[test]
fn sum_matches_numpy_on_a_run_that_splits_twice() {
    // 0.1 summed 1000 times: np.sum gives 100.00000000000001 (pairwise); a left-to-right
    // loop gives 99.9999999999986.
    assert_eq!(sum(&[0.1; 1000]), 100.000_000_000_000_01);
}

#[test]
fn sum_of_negative_zeros_is_positive_zero_like_numpy() {
    assert!(sum(&[-0.0; 9]).is_sign_positive());
    assert_eq!(sum(&[]), 0.0);
}

#[test]
fn sinc_is_one_at_zero_and_two_over_pi_at_one_half() {
    assert_eq!(sinc(0.0), 1.0);
    assert!((sinc(0.5) - 2.0 / core::f64::consts::PI).abs() < 1e-15);
}

#[test]
fn blackman_matches_numpy_for_five_points() {
    // np.blackman(5) on NumPy 2.4.4.
    assert_eq!(
        blackman(5),
        vec![
            -1.3877787807814457e-17,
            0.34,
            0.9999999999999999,
            0.34,
            -1.3877787807814457e-17
        ]
    );
    assert_eq!(blackman(1), vec![1.0]);
}
