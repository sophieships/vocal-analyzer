use vocal_core::fft::{Complex, irfft, rfft};

fn assert_close(actual: &[Complex], expected: &[(f64, f64)]) {
    assert_eq!(actual.len(), expected.len());
    for (value, &(re, im)) in actual.iter().zip(expected) {
        assert!((value.re - re).abs() < 1e-12 && (value.im - im).abs() < 1e-12);
    }
}

#[test]
fn rfft_of_a_ramp_matches_numpy_on_an_odd_length() {
    // np.fft.rfft([1, 2, 3, 4, 5]) on NumPy 2.4.4; length 5 takes the Bluestein path.
    assert_close(
        &rfft(&[1.0, 2.0, 3.0, 4.0, 5.0], 5).unwrap(),
        &[
            (15.0, 0.0),
            (-2.5, 3.440_954_801_177_934),
            (-2.5, 0.812_299_240_582_265_9),
        ],
    );
}

#[test]
fn rfft_zero_pads_to_n_and_an_impulse_is_flat() {
    assert_close(&rfft(&[1.0, 0.0, 0.0], 6).unwrap(), &[(1.0, 0.0); 4]);
    assert_close(
        &rfft(&[1.0, 0.0, 0.0, 0.0, 9.0], 4).unwrap(),
        &[(1.0, 0.0); 3],
    );
}

#[test]
fn irfft_inverts_rfft_for_even_and_odd_lengths() {
    let samples = [0.5, -1.0, 0.25, 2.0, -0.75, 1.5, 0.0, -0.5];
    for n in [4, 7, 8] {
        let spectrum = rfft(&samples, n).unwrap();
        let restored = irfft(&spectrum, n).unwrap();
        for (value, expected) in restored.iter().zip(&samples[..n]) {
            assert!((value - expected).abs() < 1e-14);
        }
    }
}

#[test]
fn irfft_ignores_the_imaginary_parts_of_the_dc_and_nyquist_bins() {
    // np.fft.irfft([10, -2+2j, -2], n=4) is [1, 2, 3, 4].
    let spectrum = [
        Complex::new(10.0, 5.0),
        Complex::new(-2.0, 2.0),
        Complex::new(-2.0, -3.0),
    ];
    let restored = irfft(&spectrum, 4).unwrap();
    for (value, expected) in restored.iter().zip([1.0, 2.0, 3.0, 4.0]) {
        assert!((value - expected).abs() < 1e-15);
    }
}

#[test]
fn a_zero_length_transform_is_rejected() {
    assert!(rfft(&[1.0], 0).is_err());
    assert!(irfft(&[], 0).is_err());
}
