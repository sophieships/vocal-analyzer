//! Each complex length's plan, its twiddles, and the forward complex transform.

use core::f64::consts::FRAC_PI_4;
use std::sync::Arc;

use super::{Complex, InvalidArgument, bluestein, stockham};
use crate::memo::cached;

/// The primes the Stockham transform has passes for; a length with a larger prime factor
/// goes through Bluestein. The generic pass's cost per point grows with the prime, and
/// above 31 it nears what Bluestein's three transforms of four times the length cost.
pub(super) const PRIMES: [usize; 11] = [2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31];

// Building a Bluestein kernel runs the same checked transform as the data.
pub(crate) type Plan = Result<Transform, InvalidArgument>;

/// How one complex length is transformed.
#[derive(Debug)]
pub(crate) enum Transform {
    /// Stockham passes of `radices`, in order, with `twiddles[t] = exp(-2 pi i t / n)`.
    Stockham {
        radices: Vec<usize>,
        twiddles: Vec<Complex>,
    },
    /// Bluestein's chirp `exp(-pi i k^2 / n)` and the spectrum of its kernel, at the power
    /// of two at or above `2n - 1`.
    Bluestein {
        chirp: Vec<Complex>,
        kernel_spectrum: Vec<Complex>,
    },
}

/// The forward transform in place, `X_k = sum_j x_j exp(-2 pi i jk / n)`.
pub(super) fn forward(data: &mut [Complex]) -> Result<(), InvalidArgument> {
    let n = data.len();
    if n <= 1 {
        return Ok(());
    }
    let plan = plan(n);
    match &*plan {
        Ok(Transform::Stockham { radices, twiddles }) => {
            stockham::transform(data, radices, twiddles)
        }
        Ok(Transform::Bluestein {
            chirp,
            kernel_spectrum,
        }) => bluestein::transform(data, chirp, kernel_spectrum),
        Err(error) => Err(error.clone()),
    }
}

/// The session's plan for length `n`, computed on a miss.
fn plan(n: usize) -> Arc<Plan> {
    cached(
        |caches| &mut caches.fft_plans,
        n,
        || {
            let mut radices = Vec::new();
            if factor(n, |p| radices.push(p)) {
                Ok(Transform::Stockham {
                    radices,
                    twiddles: (0..n).map(|index| root(index, n)).collect(),
                })
            } else {
                bluestein::plan(n)
            }
        },
    )
}

/// Check a real transform's length without allocating a throwaway plan.
pub(super) fn supports_stockham(n: usize) -> bool {
    factor(n, |_| {})
}

/// Emit radix 4 first, then the remaining primes in increasing order.
/// A leftover factor requires Bluestein.
fn factor(mut left: usize, mut emit: impl FnMut(usize)) -> bool {
    if left == 0 {
        return false;
    }
    while left.is_multiple_of(4) {
        emit(4);
        left /= 4;
    }
    for prime in PRIMES {
        while left.is_multiple_of(prime) {
            emit(prime);
            left /= prime;
        }
    }
    left == 1
}

/// `exp(-2 pi i t / n)` for `t < n`. The angle `2 pi t / n` is written as `pi/4 * (o +
/// r / n)` with the octant `o = floor(8t / n)` and `r = 8t mod n`, exact in integers; cos
/// and sin of `pi/4 * (r / n)` (even octants) or `pi/4 * ((n - r) / n)` (odd ones), at
/// most `pi/4`, are swapped and negated into the octant, exactly.
pub(crate) fn root(t: usize, n: usize) -> Complex {
    let eighths = 8 * t as u64;
    let length = n as u64;
    let octant = eighths / length;
    let remainder = eighths % length;
    let numerator = if octant.is_multiple_of(2) {
        remainder
    } else {
        length - remainder
    };
    let angle = FRAC_PI_4 * (numerator as f64 / n as f64);
    let (c, s) = (libm::cos(angle), libm::sin(angle));
    // (cos, sin) of 2 pi t / n.
    let (cos, sin) = match octant {
        0 => (c, s),
        1 => (s, c),
        2 => (-s, c),
        3 => (-c, s),
        4 => (-c, -s),
        5 => (-s, -c),
        6 => (s, -c),
        _ => (c, -s),
    };
    Complex::new(cos, -sin)
}
