use vocal_core::fft::{Complex, irfft, rfft};
use vocal_core::memo::{Caches, with_caches};

const U: f64 = 1.0 / 9_007_199_254_740_992.0;

/// Lengths that reach each path: the split over radix 2 (4, 16), radix 4 (32, 1024,
/// 16384), radix 3 (18), radix 5 (50), the generic pass for 7, 11, 13, 17, 23, 29 and 31
/// (14, 22, 26, 34, 46, 58, 62), mixed radices (360, 1200, 5292, 5760), two generic passes
/// (1102 = 2 * 19 * 29), the complex transform of odd lengths (1, 3, 5, 45, 105, 1155) and
/// Bluestein for a prime factor above 31 (37, 74, 101, 1009, 2 * 3 * 37 = 222).
const LENGTHS: [usize; 27] = [
    1, 2, 3, 4, 5, 14, 16, 18, 22, 26, 32, 34, 37, 45, 46, 50, 58, 62, 74, 101, 105, 222, 360,
    1009, 1102, 1155, 5292,
];
const LIVE_LENGTHS: [usize; 5] = [1024, 1200, 5760, 8192, 16384];
const BLUESTEIN: [usize; 5] = [37, 74, 101, 222, 1009];

/// `tests/test_rust_core/fft_bound.py`'s E_rust, rounded up over the lengths here: each
/// rfft or irfft output is within it times `||y||_2` of the exact transform. Through the
/// Stockham passes the largest is 189.7u (irfft at 1102), through Bluestein 248.7u (irfft
/// at 1009).
fn bound(n: usize) -> f64 {
    if BLUESTEIN.contains(&n) {
        256.0 * U
    } else {
        192.0 * U
    }
}

/// The bound on the norm of the error over all of a transform's outputs, relative to
/// `||y||_2`: the Stockham passes' bound is normwise, Bluestein's per output.
fn normwise(n: usize, outputs: usize) -> f64 {
    if BLUESTEIN.contains(&n) {
        bound(n) * (outputs as f64).sqrt()
    } else {
        bound(n)
    }
}

/// A signal with no structure the transforms could exploit.
fn signal(n: usize) -> Vec<f64> {
    (0..n)
        .map(|index| libm::sin(0.37 * index as f64) + 0.25 * libm::cos(1.9 * index as f64 + 0.3))
        .collect()
}

fn norm(values: impl Iterator<Item = f64>) -> f64 {
    values.map(|value| value * value).sum::<f64>().sqrt()
}

/// `a + b` and its rounding error, exactly (Knuth's TwoSum).
fn two_sum(a: f64, b: f64) -> (f64, f64) {
    let sum = a + b;
    let virtual_b = sum - a;
    (sum, (a - (sum - virtual_b)) + (b - virtual_b))
}

/// `a * b` and its rounding error, exactly (Dekker's TwoProduct, no fused multiply-add).
fn two_product(a: f64, b: f64) -> (f64, f64) {
    let split = |x: f64| {
        let scaled = 134_217_729.0 * x;
        let high = scaled - (scaled - x);
        (high, x - high)
    };
    let product = a * b;
    let ((a_high, a_low), (b_high, b_low)) = (split(a), split(b));
    let error = ((a_high * b_high - product) + a_high * b_low + a_low * b_high) + a_low * b_low;
    (product, error)
}

/// A double-double accumulator: every product and sum is carried without rounding until
/// the final value.
#[derive(Default, Clone, Copy)]
struct Exact {
    high: f64,
    low: f64,
}

impl Exact {
    fn add_product(&mut self, a: f64, b: f64) {
        let (product, product_error) = two_product(a, b);
        let (sum, sum_error) = two_sum(self.high, product);
        let low = self.low + sum_error + product_error;
        let (high, carry) = two_sum(sum, low);
        self.high = high;
        self.low = carry;
    }
}

/// `sum_j x_j exp(-2 pi i jk / n)` for `k <= n / 2`, summed in double-double with each
/// twiddle from libm's cos and sin of `2 pi (jk mod n) / n`. Each twiddle is within 17u of
/// the true one (the angle within 2 pi (0.351u + 2u), cos and sin within u each), and the
/// double-double sums are exact to about `n u^2` relative, so each bin is within
/// `17u * sum |x_j|` of the exact transform: `17u * ||y||_2` at most, with
/// `||y||_2 = sqrt(n) ||x||_2`.
fn reference_dft(samples: &[f64]) -> Vec<Complex> {
    let n = samples.len();
    (0..=n / 2)
        .map(|k| {
            let (mut re, mut im) = (Exact::default(), Exact::default());
            for (j, &x) in samples.iter().enumerate() {
                let angle = 2.0 * core::f64::consts::PI * ((j * k) % n) as f64 / n as f64;
                re.add_product(x, libm::cos(angle));
                im.add_product(x, -libm::sin(angle));
            }
            Complex::new(re.high + re.low, im.high + im.low)
        })
        .collect()
}

/// The largest |rfft - reference| over `(17u + bound) * ||y||_2`, at most 1 when the
/// transform is within its bound of the exact one.
fn worst_ratio(n: usize) -> f64 {
    let samples = signal(n);
    let output_norm = (n as f64).sqrt() * norm(samples.iter().copied());
    let reference = reference_dft(&samples);
    let actual = rfft(&samples, n).unwrap();
    assert_eq!(actual.len(), n / 2 + 1);
    actual
        .iter()
        .zip(&reference)
        .map(|(a, r)| norm([a.re - r.re, a.im - r.im].into_iter()))
        .fold(0.0, f64::max)
        / ((17.0 * U + bound(n)) * output_norm)
}

#[test]
fn rfft_agrees_with_an_exactly_summed_dft_within_the_bound() {
    // The sums cost n^2 products, so the two longest live lengths are left to the other
    // tests.
    for n in LENGTHS
        .into_iter()
        .chain(LIVE_LENGTHS)
        .filter(|&n| n <= 5760)
    {
        let ratio = worst_ratio(n);
        assert!(ratio <= 1.0, "n {n}: {ratio}");
    }
}

#[test]
fn an_impulse_has_a_flat_spectrum_and_a_constant_has_only_dc() {
    for n in LENGTHS.into_iter().chain(LIVE_LENGTHS) {
        // Exact through the Stockham passes, which add zeros to the impulse's one and
        // multiply only zeros by twiddles; within the bound through Bluestein's chirps.
        let spectrum = rfft(&[1.0], n).unwrap();
        if BLUESTEIN.contains(&n) {
            let tolerance = bound(n) * (n as f64).sqrt();
            for bin in &spectrum {
                assert!((bin.re - 1.0).abs() <= tolerance && bin.im.abs() <= tolerance);
            }
        } else {
            assert!(
                spectrum.iter().all(|bin| *bin == Complex::new(1.0, 0.0)),
                "n {n}"
            );
        }
        // ||y||_2 = sqrt(n) * 0.5 sqrt(n).
        let constant = rfft(&vec![0.5; n], n).unwrap();
        let tolerance = bound(n) * 0.5 * n as f64;
        assert!(
            (constant[0].re - 0.5 * n as f64).abs() <= tolerance,
            "n {n}"
        );
        assert_eq!(constant[0].im, 0.0);
        for bin in &constant[1..] {
            assert!(
                bin.re.abs() <= tolerance && bin.im.abs() <= tolerance,
                "n {n}"
            );
        }
    }
}

/// `cos(2 pi b j / n)` has `n / 2` at bin `b` and zeros elsewhere, within the transform's
/// bound and the input's rounding (each sample within 17u of the cosine, which moves each
/// bin by at most `17u * n`).
#[test]
fn a_cosine_on_a_bin_lands_in_that_bin() {
    for n in [6, 18, 50, 58, 74, 105, 1102, 1200, 5760] {
        for b in [1, n / 3, n / 2 - 1] {
            let samples: Vec<f64> = (0..n)
                .map(|j| libm::cos(2.0 * core::f64::consts::PI * ((b * j) % n) as f64 / n as f64))
                .collect();
            let spectrum = rfft(&samples, n).unwrap();
            let output_norm = (n as f64).sqrt() * norm(samples.iter().copied());
            let tolerance = bound(n) * output_norm + 17.0 * U * n as f64;
            for (k, bin) in spectrum.iter().enumerate() {
                let expected = if k == b { n as f64 / 2.0 } else { 0.0 };
                assert!(
                    (bin.re - expected).abs() <= tolerance && bin.im.abs() <= tolerance,
                    "n {n}, b {b}, k {k}: {bin:?}"
                );
            }
        }
    }
}

/// Parseval: `n sum x_j^2 = |X_0|^2 + 2 sum |X_k|^2 + |X_(n/2)|^2` (the last term only for
/// even `n`). The full spectrum's error norm is at most `sqrt(2) e ||y||_2` for the bins'
/// normwise bound `e`, so the two sides differ by at most `(2 d + d^2)` times the energy,
/// `d = sqrt(2) e`, plus the sums' rounding.
#[test]
fn parseval_holds() {
    for n in LENGTHS.into_iter().chain(LIVE_LENGTHS).filter(|&n| n > 1) {
        let samples = signal(n);
        let energy = n as f64 * samples.iter().map(|x| x * x).sum::<f64>();
        let spectrum = rfft(&samples, n).unwrap();
        let power = |bin: &Complex| bin.re * bin.re + bin.im * bin.im;
        let doubled_end = if n.is_multiple_of(2) {
            n / 2
        } else {
            n / 2 + 1
        };
        let spectral = power(&spectrum[0])
            + 2.0 * spectrum[1..doubled_end].iter().map(power).sum::<f64>()
            + if n.is_multiple_of(2) {
                power(&spectrum[n / 2])
            } else {
                0.0
            };
        let d = 2.0_f64.sqrt() * normwise(n, n / 2 + 1);
        let tolerance = (2.0 * d + d * d + 4.0 * n as f64 * U) * energy;
        assert!((spectral - energy).abs() <= tolerance, "n {n}");
    }
}

#[test]
fn rfft_zero_pads_to_n_and_cuts_to_n() {
    let padded = rfft(&[1.0, 0.0, 0.0], 6).unwrap();
    assert!(padded.iter().all(|bin| *bin == Complex::new(1.0, 0.0)));
    let cut = rfft(&[1.0, 0.0, 0.0, 0.0, 9.0], 4).unwrap();
    assert!(cut.iter().all(|bin| *bin == Complex::new(1.0, 0.0)));
}

/// `irfft(rfft(x))` is `x` within the two transforms' bounds: the bins' error `e ||y||_2`
/// reaches the samples as at most `sqrt(2) e ||x||_2`, and irfft adds its own.
#[test]
fn irfft_inverts_rfft_for_every_path() {
    for n in LENGTHS.into_iter().chain(LIVE_LENGTHS) {
        let samples = signal(n);
        let restored = irfft(&rfft(&samples, n).unwrap(), n).unwrap();
        assert_eq!(restored.len(), n);
        let error = norm(restored.iter().zip(&samples).map(|(a, b)| a - b));
        let tolerance = 2.0_f64.sqrt() * normwise(n, n / 2 + 1) + normwise(n, n);
        assert!(
            error <= tolerance * (1.0 + 1e-6) * norm(samples.iter().copied()),
            "n {n}: {error}"
        );
    }
}

#[test]
fn irfft_of_a_flat_spectrum_is_an_impulse() {
    for n in LENGTHS.into_iter().chain(LIVE_LENGTHS) {
        let restored = irfft(&vec![Complex::new(1.0, 0.0); n / 2 + 1], n).unwrap();
        // ||y||_2 = 1.
        assert!((restored[0] - 1.0).abs() <= bound(n), "n {n}");
        assert!(restored[1..].iter().all(|x| x.abs() <= bound(n)), "n {n}");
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
fn invalid_transform_lengths_are_rejected_before_allocation() {
    for n in [0, usize::MAX, 1 << (usize::BITS - 1)] {
        assert!(rfft(&[1.0], n).is_err());
        assert!(irfft(&[], n).is_err());
    }
}

/// A forward transform and an inverse one, in either order, in one session's caches, give
/// the bits each gives with no caches installed: the split over radix 4 (1024), over mixed
/// radices (1200), over two generic passes (1102), an odd length (45) and Bluestein (74, 1009).
/// Forward and inverse transforms share each plan.
#[test]
fn cached_forward_and_inverse_transforms_give_the_uncached_bits() {
    let bits = |values: &[Complex]| -> Vec<(u64, u64)> {
        values
            .iter()
            .map(|value| (value.re.to_bits(), value.im.to_bits()))
            .collect()
    };
    let real_bits = |values: &[f64]| -> Vec<u64> { values.iter().map(|v| v.to_bits()).collect() };
    for n in [1024, 1200, 1102, 45, 74, 1009] {
        let samples = signal(n);
        let spectrum = rfft(&samples, n).unwrap();
        let inverse = irfft(&spectrum, n).unwrap();
        for forward_first in [true, false] {
            let mut caches = Caches::default();
            let (cached_spectrum, cached_inverse, again) = with_caches(&mut caches, || {
                let (forward, backward) = if forward_first {
                    let forward = rfft(&samples, n).unwrap();
                    (forward, irfft(&spectrum, n).unwrap())
                } else {
                    let backward = irfft(&spectrum, n).unwrap();
                    (rfft(&samples, n).unwrap(), backward)
                };
                (forward, backward, rfft(&samples, n).unwrap())
            });
            let context = format!("n {n}, forward first {forward_first}");
            assert_eq!(bits(&cached_spectrum), bits(&spectrum), "{context}");
            assert_eq!(bits(&again), bits(&spectrum), "{context}");
            assert_eq!(real_bits(&cached_inverse), real_bits(&inverse), "{context}");
        }
    }
}
