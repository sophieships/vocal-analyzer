//! `np.fft.rfft` and `np.fft.irfft` (pocketfft), equal to NumPy to rounding.
//!
//! A complex transform of the full length: iterative radix-2 for powers of two, Bluestein
//! (a chirp convolution through three radix-2 transforms of the next power of two at or
//! above `2n - 1`) for every other length. Twiddles and chirps come from `libm`, each
//! computed directly from its angle. pocketfft factors other lengths into radices 2 to 7
//! and uses a real-input algorithm, so the two round differently; the parity test bounds
//! the difference.
//!
//! Lengths the live path transforms (`n` samples at 16, 44.1 and 48 kHz), each in
//! `tests/test_rust_core/test_fft_parity.py`:
//!
//! - `realtime/pitch.py` `_autocorrelate_nonnegative`: `rfft` and `irfft` at the power of
//!   two above `2L - 1` for an 80 ms pitch window (L = 1280, 3528, 3840: n = 4096, 8192,
//!   8192) and the 120 ms quality window that `quality.py` hands to `estimate_f0`
//!   (L = 1920, 5292, 5760: n = 4096, 16384, 16384).
//! - `realtime/pitch.py` `has_lower_octave_spectral_support`: `rfft` at L = 1280, 3528,
//!   3840.
//! - `realtime/quality.py` `_spectral_proxies`: `rfft` at L = 1920, 5292, 5760.
//! - `engine/sibilants.py` `sibilant_frame_frequency_view` (25 ms frames): `rfft` at
//!   L = 400, 1102, 1200.
//!
//! While the ring buffer fills, each window is shorter than its full length, by whole
//! hops for 20 ms chunks and by any count for other chunk sizes, so every length from 3
//! up (8 up for the autocorrelation's powers of two) occurs. All lengths go through the
//! same two algorithms.

use core::f64::consts::PI;
use core::ops::{Add, Mul, Sub};

use crate::InvalidArgument;
use crate::memo::cached;

/// The chirp and the kernel's spectrum of one Bluestein length and direction.
#[derive(Debug)]
pub(crate) struct BluesteinPlan {
    chirp: Vec<Complex>,
    kernel_spectrum: Vec<Complex>,
}

/// A complex float64 value; `*` is NumPy's complex multiplication.
#[derive(Debug, Clone, Copy, Default, PartialEq)]
pub struct Complex {
    pub re: f64,
    pub im: f64,
}

impl Complex {
    pub const fn new(re: f64, im: f64) -> Self {
        Self { re, im }
    }

    pub fn conj(self) -> Self {
        Self::new(self.re, -self.im)
    }

    fn scale(self, factor: f64) -> Self {
        Self::new(self.re * factor, self.im * factor)
    }

    /// `exp(i * angle)`.
    fn unit(angle: f64) -> Self {
        Self::new(libm::cos(angle), libm::sin(angle))
    }
}

impl Add for Complex {
    type Output = Self;
    fn add(self, other: Self) -> Self {
        Self::new(self.re + other.re, self.im + other.im)
    }
}

impl Sub for Complex {
    type Output = Self;
    fn sub(self, other: Self) -> Self {
        Self::new(self.re - other.re, self.im - other.im)
    }
}

impl Mul for Complex {
    type Output = Self;
    fn mul(self, other: Self) -> Self {
        Self::new(
            self.re * other.re - self.im * other.im,
            self.re * other.im + self.im * other.re,
        )
    }
}

/// `np.fft.rfft(samples, n=n)`: `samples` cut or zero-padded to `n`, `n / 2 + 1` bins.
pub fn rfft(samples: &[f64], n: usize) -> Result<Vec<Complex>, InvalidArgument> {
    check_length(n)?;
    let mut data: Vec<Complex> = (0..n)
        .map(|index| Complex::new(samples.get(index).copied().unwrap_or(0.0), 0.0))
        .collect();
    transform(&mut data, -1.0);
    data.truncate(n / 2 + 1);
    // For real input the DC bin and an even length's Nyquist bin are real, and pocketfft's
    // real transform returns their imaginary parts as exact zeros.
    data[0].im = 0.0;
    if n.is_multiple_of(2) {
        data[n / 2].im = 0.0;
    }
    Ok(data)
}

/// `np.fft.irfft(spectrum, n=n)`: `spectrum` cut or zero-padded to `n / 2 + 1` bins, read
/// as the half of a Hermitian spectrum (the imaginary parts of the DC bin and, for even
/// `n`, the Nyquist bin are ignored), inverted and scaled by `1 / n`.
pub fn irfft(spectrum: &[Complex], n: usize) -> Result<Vec<f64>, InvalidArgument> {
    check_length(n)?;
    let bin = |index: usize| spectrum.get(index).copied().unwrap_or_default();
    let mut data = vec![Complex::default(); n];
    data[0] = Complex::new(bin(0).re, 0.0);
    for index in 1..=n / 2 {
        let value = bin(index);
        if 2 * index == n {
            data[index] = Complex::new(value.re, 0.0);
        } else {
            data[index] = value;
            data[n - index] = value.conj();
        }
    }
    transform(&mut data, 1.0);
    let scale = 1.0 / n as f64;
    Ok(data.iter().map(|value| value.re * scale).collect())
}

fn check_length(n: usize) -> Result<(), InvalidArgument> {
    if n == 0 {
        return Err(InvalidArgument(
            "Invalid number of FFT data points (0) specified.",
        ));
    }
    Ok(())
}

/// The unscaled discrete Fourier transform in place, `sum_j x_j exp(sign * 2 pi i jk / n)`.
fn transform(data: &mut [Complex], sign: f64) {
    if data.len().is_power_of_two() {
        radix2(data, sign);
    } else {
        bluestein(data, sign);
    }
}

fn radix2(data: &mut [Complex], sign: f64) {
    let n = data.len();
    if n <= 1 {
        return;
    }
    let bits = n.trailing_zeros();
    for index in 0..n {
        let reversed = index.reverse_bits() >> (usize::BITS - bits);
        if reversed > index {
            data.swap(index, reversed);
        }
    }
    let twiddles = cached(
        |caches| &mut caches.twiddles,
        (n, sign > 0.0),
        || {
            (0..n / 2)
                .map(|index| Complex::unit(sign * (2.0 * PI * index as f64 / n as f64)))
                .collect()
        },
    );
    // Two stages at a time: within each block of `2 * size` points, the butterflies of the
    // stage of `size` points and then those of the next stage, on the same four points
    // `j`, `j + half`, `j + size` and `j + size + half`. Each butterfly takes the inputs and
    // the twiddle it takes in stage order, so the result is the same to the bit.
    let mut size = 2;
    while 2 * size <= n {
        let half = size / 2;
        let stride = n / size;
        for block in data.chunks_exact_mut(2 * size) {
            let (first, second) = block.split_at_mut(size);
            let (a, b) = first.split_at_mut(half);
            let (c, d) = second.split_at_mut(half);
            for (j, (((a, b), c), d)) in a
                .iter_mut()
                .zip(b.iter_mut())
                .zip(c.iter_mut())
                .zip(d.iter_mut())
                .enumerate()
            {
                let twiddle = twiddles[j * stride];
                butterfly(a, b, twiddle);
                butterfly(c, d, twiddle);
                butterfly(a, c, twiddles[j * stride / 2]);
                butterfly(b, d, twiddles[(j + half) * stride / 2]);
            }
        }
        size *= 4;
    }
    // An odd number of stages leaves the last one, of all `n` points.
    if size <= n {
        let half = size / 2;
        for block in data.chunks_exact_mut(size) {
            let (low, high) = block.split_at_mut(half);
            for ((low, high), twiddle) in low.iter_mut().zip(high.iter_mut()).zip(twiddles.iter()) {
                butterfly(low, high, *twiddle);
            }
        }
    }
}

/// `(low, high) = (low + twiddle * high, low - twiddle * high)`.
#[inline(always)]
fn butterfly(low: &mut Complex, high: &mut Complex, twiddle: Complex) {
    let twisted = twiddle * *high;
    let value = *low;
    *low = value + twisted;
    *high = value - twisted;
}

/// Bluestein's algorithm: with `w_k = exp(sign * pi i k^2 / n)`, `X_k = w_k * sum_j
/// (x_j w_j) conj(w_(k-j))`, a linear convolution computed by radix-2 transforms.
fn bluestein(data: &mut [Complex], sign: f64) {
    let n = data.len();
    let m = (2 * n - 1).next_power_of_two();
    let plan = cached(
        |caches| &mut caches.bluestein,
        (n, sign > 0.0),
        || bluestein_plan(n, m, sign),
    );
    let mut signal = vec![Complex::default(); m];
    for ((slot, value), weight) in signal.iter_mut().zip(data.iter()).zip(&plan.chirp) {
        *slot = *value * *weight;
    }
    radix2(&mut signal, -1.0);
    for (value, weight) in signal.iter_mut().zip(&plan.kernel_spectrum) {
        *value = *value * *weight;
    }
    radix2(&mut signal, 1.0);
    let scale = 1.0 / m as f64;
    for ((slot, value), weight) in data.iter_mut().zip(&signal).zip(&plan.chirp) {
        *slot = *weight * value.scale(scale);
    }
}

/// The chirp `w_k` for `k < n` and the spectrum of the kernel `conj(w_|k|)`, wrapped to
/// `m` points.
fn bluestein_plan(n: usize, m: usize, sign: f64) -> BluesteinPlan {
    // k^2 mod 2n keeps the chirp's angle within [0, 2 pi), where it is accurate.
    let period = 2 * n as u64;
    let chirp: Vec<Complex> = (0..n as u64)
        .map(|index| {
            let phase = (index * index) % period;
            Complex::unit(sign * (PI * phase as f64 / n as f64))
        })
        .collect();
    let mut kernel = vec![Complex::default(); m];
    kernel[0] = chirp[0].conj();
    for index in 1..n {
        kernel[index] = chirp[index].conj();
        kernel[m - index] = kernel[index];
    }
    radix2(&mut kernel, -1.0);
    BluesteinPlan {
        chirp,
        kernel_spectrum: kernel,
    }
}
