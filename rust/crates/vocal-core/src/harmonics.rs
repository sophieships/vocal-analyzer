//! Harmonic differences for one frame or a whole recording with voiced-track medians.

use crate::memo::{Caches, with_caches};
use crate::{fft, rounding::python_round};
use core::f64::consts::{PI, TAU};
use fft::Complex;

type Bands = [std::ops::Range<usize>; 3];

fn peaks(samples: &[f64], n: usize, bands: Bands) -> Option<[f64; 3]> {
    let peak = |bins: &[Complex]| {
        bins.iter()
            .map(|z| libm::hypot(z.re, z.im))
            .fold(0., f64::max)
    };
    if n <= 1 << 20 {
        let spectrum = fft::rfft(samples, n).ok()?;
        let [h1, h2, a3] = bands.map(|range| spectrum.get(range).map(peak));
        return Some([h1?, h2?, a3?]);
    }
    // Decimate in time. Each row contributes to just the requested bins on the original grid.
    const C: usize = 1 << 16;
    let rows = n / C;
    let mut sums = bands.each_ref().map(|b| vec![Complex::default(); b.len()]);
    let mut row = vec![0.; C];
    with_caches(&mut Caches::default(), || {
        for r in 0..rows {
            for (c, x) in row.iter_mut().enumerate() {
                *x = samples.get(r + rows * c).copied().unwrap_or_default();
            }
            let y = fft::rfft(&row, C).ok()?;
            let phase = |k: usize| {
                let (sin, cos) = libm::sincos(-TAU * (r.wrapping_mul(k) % n) as f64 / n as f64);
                Complex::new(cos, sin)
            };
            let step = phase(1);
            for (range, sum) in bands.iter().zip(&mut sums) {
                let mut w = Complex::default();
                for (i, (k, z)) in range.clone().zip(sum).enumerate() {
                    if i % 256 == 0 {
                        w = phase(k);
                    }
                    let j = k % C;
                    let bin = if j <= C / 2 {
                        *y.get(j)?
                    } else {
                        y.get(C - j)?.conj()
                    };
                    *z = *z + w * bin;
                    w = w * step;
                }
            }
        }
        Some(sums.map(|bins| peak(&bins)))
    })
}

#[derive(Debug, Default, PartialEq)]
pub struct Harmonics {
    pub raw_h1_h2_db: Option<f64>,
    pub corrected_h1_h2_db: Option<f64>,
    pub h1_a3_db: Option<f64>,
    pub raw_h1_h2_suppressed_at_high_f0: bool,
}

// Iseli & Alwan's DC-normalized resonator, evaluated at the canonical 16 kHz
// even when the recording's FFT grid has a different sample rate.
fn gain(hz: f64, formant: f64, bandwidth: f64) -> Option<f64> {
    if !formant.is_finite() || !bandwidth.is_finite() || formant <= 0.0 || bandwidth <= 0.0 {
        return None;
    }
    let r = libm::exp(-PI * bandwidth / 16000.0);
    let pole = |f| {
        let s = libm::sin(PI * f / 16000.0);
        (1.0 - r) * (1.0 - r) + 4.0 * r * s * s
    };
    let dc = pole(formant);
    let db = 10.0 * libm::log10(dc * dc / (pole(hz + formant) * pole(hz - formant)));
    db.is_finite().then_some(db)
}

/// Pass F1–F3 and B1–B3 in Hz. Missing entries disable only dependent corrections.
/// An invalid pitch, unrepresentable frequency grid or failed transform leaves
/// all differences unavailable.
pub fn harmonics(
    samples: &[f64],
    rate: f64,
    f0: f64,
    formants: &[f64],
    bandwidths: &[f64],
) -> Harmonics {
    measure(samples, rate, f0, formants, bandwidths, peaks)
}

fn measure(
    samples: &[f64],
    rate: f64,
    f0: f64,
    formants: &[f64],
    bandwidths: &[f64],
    spectrum: fn(&[f64], usize, Bands) -> Option<[f64; 3]>,
) -> Harmonics {
    if samples.len() < 2 || !rate.is_finite() || !(f0 > 0.0 && 2.0 * f0 < rate / 2.0) {
        return Harmonics::default();
    }
    let n = samples.len().next_power_of_two();
    // Subnormal spacing can round the Nyquist bin beyond the spectrum or underflow to zero.
    let spacing = rate / n as f64;
    if spacing == 0.0 {
        return Harmonics::default();
    }
    let radius = (0.25 * f0).max(20.0);
    // Spectrum bin numbers are one-based when ties round to even.
    let bin = |hz: f64| (1.0 + hz.clamp(0.0, rate / 2.0) / spacing).round_ties_even() as usize - 1;
    let a3 = formants
        .get(2)
        .map(|f| (f / f0).round_ties_even().max(1.) * f0)
        .filter(|&f| f < rate / 2.);
    let bands = [Some(f0), Some(2. * f0), a3]
        .map(|hz| hz.map_or(0..0, |f| bin(f - radius)..bin(f + radius) + 1));
    if bands.iter().any(|band| band.end > n / 2 + 1) {
        return Harmonics::default();
    }
    let Some(peaks) = spectrum(samples, n, bands) else {
        return Harmonics::default();
    };
    let [h1, h2, h3] = peaks.map(|v| {
        let amplitude = v / rate;
        (amplitude > 1e-12 && amplitude.is_finite()).then(|| 20. * libm::log10(amplitude))
    });
    let corrected = |raw: Option<f64>, hz, count| {
        let mut boost = 0.0;
        for i in 0..count {
            boost += gain(hz, *formants.get(i)?, *bandwidths.get(i)?)?;
        }
        Some(python_round(raw? - boost, 2))
    };
    let difference = |a: Option<f64>, b: Option<f64>| Some(python_round(a? - b?, 2));
    let raw_h1_h2_db = difference(h1, h2);
    let h1_star = corrected(h1, f0, 2);
    let corrected_h1_h2_db = difference(h1_star, corrected(h2, 2.0 * f0, 2));
    let h1_a3_db = a3.and_then(|hz| difference(h1_star, corrected(h3, hz, 3)));
    Harmonics {
        raw_h1_h2_db,
        corrected_h1_h2_db,
        h1_a3_db,
        raw_h1_h2_suppressed_at_high_f0: f0 > 175.0
            && raw_h1_h2_db.is_some()
            && corrected_h1_h2_db.is_none()
            && h1_a3_db.is_none(),
    }
}

#[cfg(test)]
mod tests;
