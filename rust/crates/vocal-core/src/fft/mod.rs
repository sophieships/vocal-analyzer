//! `np.fft.rfft` and `np.fft.irfft` (pocketfft), equal to NumPy to rounding.
//!
//! A real transform of even length `n` whose half length `n / 2` has no prime factor
//! above 31 runs a complex transform of the `n / 2` points
//! `x_2j + i x_2j+1` and splits its result into the spectrum (`real.rs`). Every other
//! length runs the complex transform of all `n` points with zero imaginary parts. The
//! complex transform is a mixed-radix Stockham transform with radix 4, 2, 3, 5 and a
//! generic pass for the other primes up to 31 (`stockham.rs`), or, for a
//! length with a larger prime factor, Bluestein's chirp convolution through the mixed-radix
//! transform of the power of two at or above `2n - 1` (`bluestein.rs`). An inverse
//! transform is the forward one of the conjugate, conjugated. Twiddles and chirps come from
//! `libm`, each from its angle reduced to the first octant (`plan::root`). pocketfft
//! factors lengths into radices 2 to 7 with its own real-input algorithm, so the two round
//! differently; `tests/test_rust_core/fft_bound.py` bounds the difference.
//!
//! Lengths the live path transforms (`n` samples; each list of L gives the 16, 44.1 and
//! 48 kHz lengths in that order):
//!
//! - `pitch::autocorrelate_nonnegative`: `rfft` and `irfft` at the power of
//!   two above `2L - 1` for an 80 ms pitch window (L = 1280, 3528, 3840: n = 4096, 8192,
//!   8192) and the 120 ms quality window that `quality.rs` hands to `estimate_f0`
//!   (L = 1920, 5292, 5760: n = 4096, 16384, 16384).
//! - `pitch::has_lower_octave_spectral_support`: `rfft` at L = 1280, 3528,
//!   3840.
//! - `quality::spectral_proxies`: `rfft` at L = 1920, 5292, 5760.
//! - `benchmarks/sibilants.py` `sibilant_frame_frequency_view` (25 ms frames): `rfft` at
//!   L = 400, 1102 (half 551 = 19 * 29), 1200.
//!
//! While the ring buffer fills, each window is shorter than its full length, by whole
//! hops for 20 ms chunks and by any count for other chunk sizes, so every length from 3
//! up (8 up for the autocorrelation's powers of two) occurs, and the configured rate can
//! be any integer from 8 to 192 kHz, so a full length can have any factors.

mod bluestein;
mod plan;
mod real;
mod stockham;

use core::ops::{Add, Mul, Sub};

use crate::InvalidArgument;
pub(crate) use plan::Plan;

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

    /// `-i * self`, exact.
    fn times_minus_i(self) -> Self {
        Self::new(self.im, -self.re)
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
///
/// # Errors
/// Rejects zero, unrepresentable workspace sizes and inconsistent transform plans.
pub fn rfft(samples: &[f64], n: usize) -> Result<Vec<Complex>, InvalidArgument> {
    check_length(n)?;
    let sample = |index: usize| samples.get(index).copied().unwrap_or(0.0);
    if real::splits(n) {
        return real::forward(sample, n);
    }
    let mut data: Vec<Complex> = (0..n)
        .map(|index| Complex::new(sample(index), 0.0))
        .collect();
    plan::forward(&mut data)?;
    data.truncate(n / 2 + 1);
    // For real input the DC bin and an even length's Nyquist bin are real, and pocketfft's
    // real transform returns their imaginary parts as exact zeros.
    data.first_mut().ok_or(EMPTY)?.im = 0.0;
    if n.is_multiple_of(2) {
        data.last_mut().ok_or(EMPTY)?.im = 0.0;
    }
    Ok(data)
}

/// `np.fft.irfft(spectrum, n=n)`: `spectrum` cut or zero-padded to `n / 2 + 1` bins, read
/// as the half of a Hermitian spectrum (the imaginary parts of the DC bin and, for even
/// `n`, the Nyquist bin are ignored), inverted and scaled by `1 / n`.
///
/// # Errors
/// Rejects the same lengths and inconsistent plans as [`rfft`].
pub fn irfft(spectrum: &[Complex], n: usize) -> Result<Vec<f64>, InvalidArgument> {
    check_length(n)?;
    let bin = |index: usize| spectrum.get(index).copied().unwrap_or_default();
    if real::splits(n) {
        return real::inverse(bin, n);
    }
    // The conjugate of the Hermitian spectrum, transformed forwards: the conjugate of the
    // inverse transform, whose real part is the output.
    let mut data = vec![Complex::default(); n];
    let (dc, rest) = data.split_first_mut().ok_or(EMPTY)?;
    *dc = Complex::new(bin(0).re, 0.0);
    let (pairs, center) = mirrored(rest);
    for (i, (low, high)) in pairs.enumerate() {
        let value = bin(i + 1);
        *low = value.conj();
        *high = value;
    }
    if let Some(nyquist) = center {
        *nyquist = Complex::new(bin(n / 2).re, 0.0);
    }
    plan::forward(&mut data)?;
    let scale = 1.0 / n as f64;
    Ok(data.iter().map(|value| value.re * scale).collect())
}

/// With DC removed, pair bin k with bin n-k. An even transform has one unpaired bin.
fn mirrored(
    values: &mut [Complex],
) -> (
    impl ExactSizeIterator<Item = (&mut Complex, &mut Complex)>,
    Option<&mut Complex>,
) {
    let half = values.len() / 2;
    let (low, rest) = values.split_at_mut(half);
    let (center, high) = rest.split_at_mut(rest.len() - half);
    (
        low.iter_mut().zip(high.iter_mut().rev()),
        center.first_mut(),
    )
}

const EMPTY: InvalidArgument = InvalidArgument("Invalid number of FFT data points (0) specified.");

fn check_length(n: usize) -> Result<(), InvalidArgument> {
    if n == 0 {
        return Err(EMPTY);
    }
    // A split transform needs n/2 + 1 bins. Bluestein needs the power of two at
    // or above 2n - 1, and squares chirp indices in u64. Only factor unusually
    // large lengths here so ordinary frames go straight to the cached plan.
    const MAX_BINS: usize = isize::MAX as usize / size_of::<Complex>();
    if n > MAX_BINS / 4 || u32::try_from(n - 1).is_err() {
        let fits = if real::splits(n) {
            n / 2 < MAX_BINS
        } else {
            n <= MAX_BINS && plan::supports_stockham(n)
        };
        if !fits {
            return Err(InvalidArgument("FFT length exceeds workspace limits"));
        }
    }
    Ok(())
}
