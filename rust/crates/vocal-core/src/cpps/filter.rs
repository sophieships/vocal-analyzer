//! Praat's rectangular cutoff has support over the entire padded recording.
//! Even in digital silence its tails determine the log spectrum. Transform
//! the padded PCM in place, splitting by frequency to preserve those tails.

use core::f64::consts::TAU;

use crate::fft::{Complex, irfft, rfft};

const BLOCK: usize = 65_536;

pub(super) fn low_pass(pcm: &mut [f64], rate: usize) -> Option<()> {
    let n = pcm.len();
    // The caller pads both ends and filters only when downsampling.
    if !n.is_power_of_two() || n < 2 * super::WINDOW || rate <= super::RATE {
        return None;
    }
    let cutoff = n as f64 * 5000.0 / rate as f64;
    let end = cutoff as usize;
    let block = BLOCK.min(n);
    let stride = n / block;
    // Each split puts the even bins first and the odd bins second. Within
    // a leaf the remaining high bits of the bin number are in natural order.
    let index = |k: usize| {
        let leaf = (k % stride).reverse_bits().rotate_left(stride.ilog2());
        leaf * block + k / stride
    };
    transform(pcm, false)?;
    // Verified with impulses: the transition bin keeps only its real part for
    // a cutoff in the first half of an interval. Average the two Hartley coefficients.
    if cutoff - (end as f64) < 0.5 {
        let k = end.checked_sub(1)?;
        let [a, b] = pcm.get_disjoint_mut([index(k), index(n - k)]).ok()?;
        *a = (*a + *b) * 0.5;
        *b = *a;
    }
    for base in 0..stride {
        let offset = index(base);
        let first = (end - base).div_ceil(stride);
        let last = (n - end - base) / stride;
        pcm.get_mut(offset + first..=offset + last)?.fill(0.0);
    }
    transform(pcm, true)
}

// A real Hartley spectrum H[k] = Re X[k] - Im X[k] fits in the PCM buffer.
// H[n-k] gives the other half of each complex Fourier coefficient.
fn transform(pcm: &mut [f64], inverse: bool) -> Option<()> {
    let n = pcm.len();
    if n > BLOCK {
        let (even, odd) = pcm.split_at_mut(n / 2);
        if !inverse {
            butterfly(even, odd);
            rotate(odd);
        }
        transform(even, inverse)?;
        transform(odd, inverse)?;
        if inverse {
            rotate(odd);
            butterfly(even, odd);
            for x in pcm {
                *x *= 0.5;
            }
        }
    } else if inverse {
        // The mirrored sequence starts with DC, then runs from n-1 to n/2.
        let mirrors = pcm.first().into_iter().chain(pcm.iter().rev());
        let bins: Vec<_> = pcm
            .iter()
            .take(n / 2 + 1)
            .zip(mirrors)
            .map(|(&a, &b)| Complex::new((a + b) * 0.5, (b - a) * 0.5))
            .collect();
        pcm.copy_from_slice(&irfft(&bins, n).ok()?);
    } else {
        let bins = rfft(pcm, n).ok()?;
        for (k, bin) in bins.iter().enumerate() {
            *pcm.get_mut(k)? = bin.re - bin.im;
            *pcm.get_mut((n - k) % n)? = bin.re + bin.im;
        }
    }
    Some(())
}

fn butterfly(even: &mut [f64], odd: &mut [f64]) {
    for (a, b) in even.iter_mut().zip(odd) {
        (*a, *b) = (*a + *b, *a - *b);
    }
}

// A half-bin shift in the odd branch mixes j and m-j. This reflection
// is its own inverse, with fixed points at 0 and m/2.
fn rotate(odd: &mut [f64]) {
    let m = odd.len();
    let (front, back) = odd.split_at_mut(m / 2);
    for ((j, a), b) in front
        .iter_mut()
        .enumerate()
        .skip(1)
        .zip(back.iter_mut().rev())
    {
        let (s, c) = libm::sincos(TAU * j as f64 / (2 * m) as f64);
        (*a, *b) = (c * *a + s * *b, s * *a - c * *b);
    }
}
