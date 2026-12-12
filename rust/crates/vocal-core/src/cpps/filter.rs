//! Praat's rectangular cutoff has support over the entire padded recording.
//! Even in digital silence its tails determine the log spectrum. Transform
//! the padded PCM in place, splitting by frequency to preserve those tails.

use core::f64::consts::TAU;

use crate::fft::{Complex, irfft, rfft};

const BLOCK: usize = 65_536;

pub(super) fn low_pass(pcm: &mut [f64], rate: usize) {
    let n = pcm.len();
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
    transform(pcm, false);
    // Verified with impulses: the transition bin keeps only its real part for
    // a cutoff in the first half of an interval. Average the two Hartley coefficients.
    if cutoff - (end as f64) < 0.5 {
        let a = index(end - 1);
        let b = index(n - (end - 1));
        pcm[a] = (pcm[a] + pcm[b]) * 0.5;
        pcm[b] = pcm[a];
    }
    for base in 0..stride {
        let offset = index(base);
        let first = (end - base).div_ceil(stride);
        let last = (n - end - base) / stride;
        pcm[offset + first..=offset + last].fill(0.0);
    }
    transform(pcm, true);
}

// A real Hartley spectrum H[k] = Re X[k] - Im X[k] fits in the PCM buffer.
// H[n-k] gives the other half of each complex Fourier coefficient.
fn transform(pcm: &mut [f64], inverse: bool) {
    let n = pcm.len();
    if n > BLOCK {
        let (even, odd) = pcm.split_at_mut(n / 2);
        if !inverse {
            butterfly(even, odd);
            rotate(odd);
        }
        transform(even, inverse);
        transform(odd, inverse);
        if inverse {
            rotate(odd);
            butterfly(even, odd);
            for x in pcm {
                *x *= 0.5;
            }
        }
    } else if inverse {
        let bins: Vec<_> = (0..=n / 2)
            .map(|k| {
                let (a, b) = (pcm[k], pcm[(n - k) % n]);
                Complex::new((a + b) * 0.5, (b - a) * 0.5)
            })
            .collect();
        pcm.copy_from_slice(&irfft(&bins, n).expect("positive FFT length"));
    } else {
        let bins = rfft(pcm, n).expect("positive FFT length");
        for (k, bin) in bins.iter().enumerate() {
            pcm[k] = bin.re - bin.im;
            pcm[(n - k) % n] = bin.re + bin.im;
        }
    }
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
    for j in 1..m / 2 {
        let (s, c) = libm::sincos(TAU * j as f64 / (2 * m) as f64);
        let (a, b) = (odd[j], odd[m - j]);
        odd[j] = c * a + s * b;
        odd[m - j] = s * a - c * b;
    }
}
