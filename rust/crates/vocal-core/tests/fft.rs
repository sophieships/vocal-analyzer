use vocal_core::fft::{Complex, irfft, rfft};
use vocal_core::memo::{Caches, with_caches};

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

/// A forward transform and an inverse one, in either order, in one session's caches, give
/// the bits each gives with no caches installed. 1024 runs radix 2 and 1200 Bluestein
/// (through radix 2 at 4096 points, in both directions), so a twiddle or a plan cached for
/// one direction and read for the other changes the result.
#[test]
fn cached_forward_and_inverse_transforms_give_the_uncached_bits() {
    for n in [1024, 1200] {
        let signal: Vec<f64> = (0..n)
            .map(|index| libm::sin(0.37 * index as f64) + 0.25 * libm::cos(1.9 * index as f64))
            .collect();
        let spectrum = rfft(&signal, n).unwrap();
        let inverse = irfft(&spectrum, n).unwrap();
        let bits = |values: &[Complex]| -> Vec<(u64, u64)> {
            values
                .iter()
                .map(|value| (value.re.to_bits(), value.im.to_bits()))
                .collect()
        };
        let real_bits =
            |values: &[f64]| -> Vec<u64> { values.iter().map(|v| v.to_bits()).collect() };
        for forward_first in [true, false] {
            let mut caches = Caches::default();
            let (cached_spectrum, cached_inverse) = with_caches(&mut caches, || {
                if forward_first {
                    let forward = rfft(&signal, n).unwrap();
                    (forward, irfft(&spectrum, n).unwrap())
                } else {
                    let backward = irfft(&spectrum, n).unwrap();
                    (rfft(&signal, n).unwrap(), backward)
                }
            });
            assert_eq!(
                bits(&cached_spectrum),
                bits(&spectrum),
                "n {n}, forward first {forward_first}"
            );
            assert_eq!(
                real_bits(&cached_inverse),
                real_bits(&inverse),
                "n {n}, forward first {forward_first}"
            );
        }
    }
}
