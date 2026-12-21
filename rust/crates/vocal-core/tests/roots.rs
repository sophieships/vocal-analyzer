use vocal_core::fft::Complex;
use vocal_core::roots::{autocorrelation, roots};

/// Roots sorted by real part, then imaginary part.
fn sorted(mut values: Vec<Complex>) -> Vec<Complex> {
    values.sort_by(|a, b| a.re.total_cmp(&b.re).then(a.im.total_cmp(&b.im)));
    values
}

fn assert_close(actual: &[Complex], expected: &[(f64, f64)], tolerance: f64) {
    assert_eq!(actual.len(), expected.len(), "{actual:?}");
    for (root, &(re, im)) in actual.iter().zip(expected) {
        assert!(
            (root.re - re).abs() <= tolerance && (root.im - im).abs() <= tolerance,
            "{actual:?} against {expected:?}"
        );
    }
}

/// The coefficients of `prod (x - root)`, highest power first.
fn polynomial(roots: &[(f64, f64)]) -> Vec<f64> {
    let mut coefficients = vec![Complex::new(1.0, 0.0)];
    for &(re, im) in roots {
        let root = Complex::new(re, im);
        let mut next = coefficients.clone();
        next.push(Complex::new(0.0, 0.0));
        for (index, &coefficient) in coefficients.iter().enumerate() {
            next[index + 1] = next[index + 1] - coefficient * root;
        }
        coefficients = next;
    }
    coefficients.iter().map(|c| c.re).collect()
}

#[test]
fn a_quadratic_with_real_roots() {
    let found = sorted(roots(&[1.0, -3.0, 2.0]).unwrap());
    assert_close(&found, &[(1.0, 0.0), (2.0, 0.0)], 1e-14);
}

#[test]
fn a_quadratic_with_a_conjugate_pair() {
    let found = sorted(roots(&[1.0, 0.0, 1.0]).unwrap());
    assert_close(&found, &[(0.0, -1.0), (0.0, 1.0)], 1e-14);
}

#[test]
fn the_leading_coefficient_need_not_be_one() {
    let found = sorted(roots(&[2.0, -6.0, 4.0]).unwrap());
    assert_close(&found, &[(1.0, 0.0), (2.0, 0.0)], 1e-14);
}

#[test]
fn trailing_zeros_become_zero_roots_and_leading_zeros_are_dropped() {
    let found = sorted(roots(&[0.0, 1.0, -1.0, 0.0, 0.0]).unwrap());
    assert_close(&found, &[(0.0, 0.0), (0.0, 0.0), (1.0, 0.0)], 0.0);
}

#[test]
fn constants_and_the_zero_polynomial_have_no_roots() {
    assert!(roots(&[5.0]).unwrap().is_empty());
    assert!(roots(&[0.0, 0.0]).unwrap().is_empty());
    assert!(roots(&[]).unwrap().is_empty());
}

#[test]
fn an_lpc_sized_polynomial_recovers_its_nine_pole_pairs() {
    // Nine conjugate pairs inside the unit circle, as an 18th-order LPC fit has.
    let pairs: Vec<(f64, f64)> = (0..9)
        .map(|k| {
            let angle = 0.3 + 0.3 * f64::from(k);
            let radius = 0.95 - 0.04 * f64::from(k);
            (radius * libm::cos(angle), radius * libm::sin(angle))
        })
        .collect();
    let all: Vec<(f64, f64)> = pairs
        .iter()
        .flat_map(|&(re, im)| [(re, im), (re, -im)])
        .collect();
    let mut expected = all.clone();
    expected.sort_by(|a, b| a.0.total_cmp(&b.0).then(a.1.total_cmp(&b.1)));
    let found = sorted(roots(&polynomial(&all)).unwrap());
    assert_close(&found, &expected, 1e-9);
}

#[test]
fn nonfinite_coefficients_and_overflow_cannot_stall_balancing() {
    assert!(roots(&[f64::NAN, 1.0]).is_err());
    assert!(roots(&[1e-300, 0.0, 1e100]).is_err());
    assert!(roots(&[1.0, 0.0, f64::MAX, f64::MAX]).is_err());
}

#[test]
fn badly_scaled_coefficients_still_converge() {
    // Roots 1e-3, 1 and 1e3: the companion matrix spans six orders of magnitude.
    let found = sorted(roots(&polynomial(&[(1e-3, 0.0), (1.0, 0.0), (1e3, 0.0)])).unwrap());
    assert_close(&found[..2], &[(1e-3, 0.0), (1.0, 0.0)], 1e-12);
    assert!((found[2].re - 1e3).abs() <= 1e-9);
}

#[test]
fn roots_spanning_eight_decades_keep_their_relative_accuracy() {
    // Roots 1e-4 to 1e4: without balancing, the smallest come back with relative errors
    // near 1e-7; balanced, every root is within a few ulps.
    let expected: Vec<(f64, f64)> = (-4..=4)
        .map(|k| (libm::pow(10.0, f64::from(k)), 0.0))
        .collect();
    let found = sorted(roots(&polynomial(&expected)).unwrap());
    assert_eq!(found.len(), expected.len());
    for (root, &(re, _)) in found.iter().zip(&expected) {
        assert!(
            (root.re - re).abs() <= 1e-12 * re && root.im == 0.0,
            "{found:?}"
        );
    }
}

#[test]
fn autocorrelation_lags_are_the_lagged_products() {
    // 1*1 + 2*2 + 3*3, 2*1 + 3*2, 3*1.
    assert_eq!(autocorrelation(&[1.0, 2.0, 3.0], 2), vec![14.0, 8.0, 3.0]);
    assert_eq!(autocorrelation(&[1.0, 2.0, 3.0], 5), vec![14.0, 8.0, 3.0]);
    assert!(autocorrelation(&[], 2).is_empty());
}
