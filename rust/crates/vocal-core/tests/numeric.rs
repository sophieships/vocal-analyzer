use vocal_core::numeric::{
    blackman, hamming, hanning, mean, median, percentile, polyfit_linear, rfftfreq, sinc, std, sum,
};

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

const PITCHES: [f64; 5] = [180.0, 182.5, 179.25, 200.0, 181.0];

#[test]
fn mean_and_std_divide_by_the_count() {
    // Deviations from 184.55: -4.55, -2.05, -5.3, 15.45, -3.55; their mean square is
    // 60.86 and its root 7.8012819...
    assert_eq!(mean(&PITCHES), 184.55);
    assert!((std(&PITCHES) - 7.801_281_945_936_834).abs() < 1e-14);
    assert!(mean(&[]).is_nan());
}

#[test]
fn median_takes_the_middle_value_or_the_mean_of_the_middle_pair() {
    assert_eq!(median(&PITCHES), 181.0);
    assert_eq!(median(&[-0.0]).to_bits(), 0.0_f64.to_bits());
    assert_eq!(median(&PITCHES[..4]), 181.25);
    assert!(median(&[1.0, f64::NAN, 2.0]).is_nan());
}

#[test]
fn percentile_interpolates_linearly_from_the_nearer_end() {
    // Sorted 179.25, 180, 181, 182.5, 200 at virtual indexes 0.2, 1, 2, 3, 3.8.
    assert_eq!(
        percentile(&PITCHES, &[5.0, 25.0, 50.0, 75.0, 95.0]).unwrap(),
        vec![179.4, 180.0, 181.0, 182.5, 196.5]
    );
    assert_eq!(
        percentile(&[7.0], &[0.0, 50.0, 100.0]).unwrap(),
        vec![7.0; 3]
    );
    assert!(percentile(&[], &[50.0]).is_err());
    assert!(percentile(&PITCHES, &[100.5]).is_err());
}

#[test]
fn cosine_windows_match_numpy() {
    assert_eq!(hanning(5), vec![0.0, 0.5, 1.0, 0.5, 0.0]);
    // np.hamming(4) on NumPy 2.4.4.
    assert_eq!(
        hamming(4),
        vec![
            0.080_000_000_000_000_02,
            0.770_000_000_000_000_1,
            0.770_000_000_000_000_1,
            0.080_000_000_000_000_02
        ]
    );
    assert_eq!(hanning(1), vec![1.0]);
    assert!(hamming(0).is_empty());
}

#[test]
fn rfftfreq_spaces_bins_by_the_rate_over_the_length() {
    assert_eq!(rfftfreq(5, 1.0 / 16_000.0), vec![0.0, 3200.0, 6400.0]);
}

#[test]
fn polyfit_linear_recovers_an_exact_line_and_rejects_one_point() {
    let (slope, intercept) = polyfit_linear(&[1.0, 2.0, 3.0], &[500.0, 1500.0, 2500.0]).unwrap();
    assert_eq!((slope, intercept), (1000.0, -500.0));
    assert!(polyfit_linear(&[1.0], &[2.0]).is_err());
    assert!(polyfit_linear(&[1.0, 2.0], &[2.0]).is_err());
}
