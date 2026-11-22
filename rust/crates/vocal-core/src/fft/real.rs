//! A real transform of even length `n = 2m` through the complex transform of `m` points.
//!
//! With `z_j = x_2j + i x_2j+1` and `Z` its `m`-point transform, the transforms of the
//! even and odd samples are `E_k = (Z_k + conj Z_(m-k)) / 2` and `O_k = -i (Z_k -
//! conj Z_(m-k)) / 2`, and `X_k = E_k + w^k O_k`, `X_(m-k) = conj(E_k - w^k O_k)` with
//! `w = exp(-2 pi i / n)`. The inverse runs the same steps backwards.

use super::Complex;
use super::plan::{forward as complex_forward, radices, root};
use crate::memo::cached;
use std::sync::Arc;

/// Whether a real transform of length `n` goes through the split: `n` is even and the
/// Stockham transform handles `n / 2`.
pub(super) fn splits(n: usize) -> bool {
    n.is_multiple_of(2) && radices(n / 2).is_some()
}

/// `w^k` for `k = 0..=m/2`.
fn split_twiddles(n: usize) -> Arc<Vec<Complex>> {
    cached(
        |caches| &mut caches.fft_splits,
        n,
        || (0..=n / 4).map(|index| root(index, n)).collect(),
    )
}

/// The `m + 1` bins of the real samples `sample(0..n)`.
pub(super) fn forward(sample: impl Fn(usize) -> f64, n: usize) -> Vec<Complex> {
    let m = n / 2;
    let mut data: Vec<Complex> = (0..m)
        .map(|index| Complex::new(sample(2 * index), sample(2 * index + 1)))
        .collect();
    complex_forward(&mut data);
    let twiddles = split_twiddles(n);
    let mut bins = vec![Complex::default(); m + 1];
    bins[0] = Complex::new(data[0].re + data[0].im, 0.0);
    bins[m] = Complex::new(data[0].re - data[0].im, 0.0);
    for k in 1..m.div_ceil(2) {
        let (low, high) = (data[k], data[m - k].conj());
        let even = (low + high).scale(0.5);
        let odd = (low - high).scale(0.5).times_minus_i();
        let twisted = twiddles[k] * odd;
        bins[k] = even + twisted;
        bins[m - k] = (even - twisted).conj();
    }
    if m.is_multiple_of(2) && m > 0 {
        // E and O are real and imaginary parts of Z there, and w^(m/2) = -i.
        bins[m / 2] = data[m / 2].conj();
    }
    bins
}

/// The `n` samples whose spectrum's first `m + 1` bins are `bin(0..=m)`, scaled by `1 / n`.
/// It forms `2 Z` from the bins, with `2 E_k = X_k + conj X_(m-k)` and `2 O_k = conj(w^k)
/// (X_k - conj X_(m-k))`, and transforms its conjugate forwards.
pub(super) fn inverse(bin: impl Fn(usize) -> Complex, n: usize) -> Vec<f64> {
    let m = n / 2;
    let twiddles = split_twiddles(n);
    let (first, last) = (bin(0).re, bin(m).re);
    let mut data = vec![Complex::default(); m];
    data[0] = Complex::new(first + last, first - last).conj();
    for k in 1..m.div_ceil(2) {
        let (low, high) = (bin(k), bin(m - k).conj());
        let even = low + high;
        let odd = twiddles[k].conj() * (low - high);
        // i * odd
        let turned = Complex::new(-odd.im, odd.re);
        data[k] = (even + turned).conj();
        data[m - k] = even - turned;
    }
    if m.is_multiple_of(2) && m > 0 {
        data[m / 2] = bin(m / 2).scale(2.0);
    }
    complex_forward(&mut data);
    let scale = 1.0 / n as f64;
    let mut samples = Vec::with_capacity(n);
    for value in &data {
        samples.push(value.re * scale);
        samples.push(-value.im * scale);
    }
    samples
}
