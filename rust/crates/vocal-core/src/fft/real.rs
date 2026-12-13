//! A real transform of even length `n = 2m` through the complex transform of `m` points.
//!
//! With `z_j = x_2j + i x_2j+1` and `Z` its `m`-point transform, the transforms of the
//! even and odd samples are `E_k = (Z_k + conj Z_(m-k)) / 2` and `O_k = -i (Z_k -
//! conj Z_(m-k)) / 2`, and `X_k = E_k + w^k O_k`, `X_(m-k) = conj(E_k - w^k O_k)` with
//! `w = exp(-2 pi i / n)`. The inverse runs the same steps backwards.

use super::plan::{forward as complex_forward, root, supports_stockham};
use super::{Complex, EMPTY, InvalidArgument, mirrored};
use crate::memo::cached;
use std::sync::Arc;

const BAD_SPLIT: InvalidArgument = InvalidArgument("Missing FFT split twiddles");

/// Whether a real transform of length `n` goes through the split: `n` is even and the
/// Stockham transform handles `n / 2`.
pub(super) fn splits(n: usize) -> bool {
    n.is_multiple_of(2) && supports_stockham(n / 2)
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
pub(super) fn forward(
    sample: impl Fn(usize) -> f64,
    n: usize,
) -> Result<Vec<Complex>, InvalidArgument> {
    let m = n / 2;
    // Each pair can be unpacked in place. Reserve the final slot for Nyquist.
    let mut data = Vec::with_capacity(m + 1);
    data.extend((0..m).map(|i| Complex::new(sample(2 * i), sample(2 * i + 1))));
    complex_forward(&mut data)?;
    let (first, rest) = data.split_first_mut().ok_or(EMPTY)?;
    let nyquist = Complex::new(first.re - first.im, 0.0);
    *first = Complex::new(first.re + first.im, 0.0);
    let (pairs, center) = mirrored(rest);
    let twiddles = split_twiddles(n);
    let weights = twiddles.get(1..=pairs.len()).ok_or(BAD_SPLIT)?;
    for ((low, high), &twiddle) in pairs.zip(weights) {
        let reflected = high.conj();
        let even = (*low + reflected).scale(0.5);
        let odd = (*low - reflected).scale(0.5).times_minus_i();
        let twisted = twiddle * odd;
        *low = even + twisted;
        *high = (even - twisted).conj();
    }
    if let Some(mid) = center {
        // E and O are real and imaginary parts of Z there, and w^(m/2) = -i.
        *mid = mid.conj();
    }
    data.push(nyquist);
    Ok(data)
}

/// The `n` samples whose spectrum's first `m + 1` bins are `bin(0..=m)`, scaled by `1 / n`.
/// It forms `2 Z` from the bins, with `2 E_k = X_k + conj X_(m-k)` and `2 O_k = conj(w^k)
/// (X_k - conj X_(m-k))`, and transforms its conjugate forwards.
pub(super) fn inverse(
    bin: impl Fn(usize) -> Complex,
    n: usize,
) -> Result<Vec<f64>, InvalidArgument> {
    let m = n / 2;
    let (first, last) = (bin(0).re, bin(m).re);
    let mut data = vec![Complex::default(); m];
    let (dc, rest) = data.split_first_mut().ok_or(EMPTY)?;
    *dc = Complex::new(first + last, first - last).conj();
    let (pairs, center) = mirrored(rest);
    let twiddles = split_twiddles(n);
    let weights = twiddles.get(1..=pairs.len()).ok_or(BAD_SPLIT)?;
    for (i, ((a, b), &twiddle)) in pairs.zip(weights).enumerate() {
        let k = i + 1;
        let (low, high) = (bin(k), bin(m - k).conj());
        let even = low + high;
        let odd = twiddle.conj() * (low - high);
        // i * odd
        let turned = Complex::new(-odd.im, odd.re);
        *a = (even + turned).conj();
        *b = even - turned;
    }
    if let Some(mid) = center {
        *mid = bin(m / 2).scale(2.0);
    }
    complex_forward(&mut data)?;
    let scale = 1.0 / n as f64;
    let mut samples = Vec::with_capacity(n);
    for value in &data {
        samples.push(value.re * scale);
        samples.push(-value.im * scale);
    }
    Ok(samples)
}
