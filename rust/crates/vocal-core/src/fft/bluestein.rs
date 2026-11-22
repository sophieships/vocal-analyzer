//! Bluestein's algorithm for a length with a prime factor above 31: with
//! `w_k = exp(-pi i k^2 / n)`, `X_k = w_k * sum_j (x_j w_j) conj(w_(k-j))`, a linear
//! convolution computed by mixed-radix transforms of the power of two at or above
//! `2n - 1`.

use super::Complex;
use super::plan::{Plan, forward, root};

/// The chirp and the kernel spectrum for length `n`.
pub(super) fn plan(n: usize) -> Plan {
    let m = (2 * n - 1).next_power_of_two();
    // k^2 mod 2n, exact in integers, gives the angle pi k^2 / n as a turn fraction.
    let period = 2 * n as u64;
    let chirp: Vec<Complex> = (0..n as u64)
        .map(|index| root(((index * index) % period) as usize, 2 * n))
        .collect();
    let mut kernel = vec![Complex::default(); m];
    kernel[0] = chirp[0].conj();
    for index in 1..n {
        kernel[index] = chirp[index].conj();
        kernel[m - index] = kernel[index];
    }
    forward(&mut kernel);
    Plan::Bluestein {
        chirp,
        kernel_spectrum: kernel,
    }
}

pub(super) fn transform(data: &mut [Complex], chirp: &[Complex], kernel_spectrum: &[Complex]) {
    let m = kernel_spectrum.len();
    let mut signal = vec![Complex::default(); m];
    for ((slot, value), weight) in signal.iter_mut().zip(data.iter()).zip(chirp) {
        *slot = *value * *weight;
    }
    forward(&mut signal);
    // The inverse transform of the product, as the conjugate of the forward transform of
    // its conjugate.
    for (value, weight) in signal.iter_mut().zip(kernel_spectrum) {
        *value = (*value * *weight).conj();
    }
    forward(&mut signal);
    let scale = 1.0 / m as f64;
    for ((slot, value), weight) in data.iter_mut().zip(&signal).zip(chirp) {
        *slot = *weight * value.conj().scale(scale);
    }
}
