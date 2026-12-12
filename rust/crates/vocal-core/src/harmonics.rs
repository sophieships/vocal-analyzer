//! Harmonic differences for one frame or a whole recording with voiced-track medians.

use crate::{fft, rounding::python_round};
use core::f64::consts::PI;

#[derive(Debug, Default)]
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
pub fn harmonics(
    samples: &[f64],
    rate: f64,
    f0: f64,
    formants: &[f64],
    bandwidths: &[f64],
) -> Harmonics {
    if samples.len() < 2 || !rate.is_finite() || !(f0 > 0.0 && 2.0 * f0 < rate / 2.0) {
        return Harmonics::default();
    }
    // Preserve the original FFT grid and hypot rounding for ordinary recordings.
    // For long imports the LTAS tapers conserve power across overlapping blocks.
    let long = samples.len() > 1 << 22;
    let n = if long {
        1 << 18
    } else {
        samples.len().next_power_of_two()
    };
    let spectrum = (!long).then(|| fft::rfft(samples, n).expect("nonempty spectrum"));
    let power = long.then(|| crate::ltas::spectrum(samples, n));
    let radius = (0.25 * f0).max(20.0);
    // Spectrum bin numbers are one-based when ties round to even.
    let bin = |hz: f64| {
        (1.0 + hz.clamp(0.0, rate / 2.0) / (rate / n as f64)).round_ties_even() as usize - 1
    };
    let peak = |hz: f64| {
        let bins = bin(hz - radius)..=bin(hz + radius);
        let amplitude = if let Some(power) = &power {
            let max = power[bins].iter().copied().fold(0.0, f64::max);
            libm::sqrt(max * n as f64 / samples.len() as f64)
        } else {
            spectrum.as_ref().expect("short spectrum")[bins]
                .iter()
                .map(|z| libm::hypot(z.re, z.im))
                .fold(0.0, f64::max)
        } / rate;
        (amplitude > 1e-12 && amplitude.is_finite()).then(|| 20.0 * libm::log10(amplitude))
    };
    let corrected = |raw: Option<f64>, hz, count| {
        let mut boost = 0.0;
        for i in 0..count {
            boost += gain(hz, *formants.get(i)?, *bandwidths.get(i)?)?;
        }
        Some(python_round(raw? - boost, 2))
    };
    let difference = |a: Option<f64>, b: Option<f64>| Some(python_round(a? - b?, 2));
    let (h1, h2) = (peak(f0), peak(2.0 * f0));
    let raw_h1_h2_db = difference(h1, h2);
    let h1_star = corrected(h1, f0, 2);
    let corrected_h1_h2_db = difference(h1_star, corrected(h2, 2.0 * f0, 2));
    let h1_a3_db = formants.get(2).and_then(|f3| {
        let a3 = (f3 / f0).round_ties_even().max(1.0) * f0;
        if a3 >= rate / 2.0 {
            return None;
        }
        difference(h1_star, corrected(peak(a3), a3, 3))
    });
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
