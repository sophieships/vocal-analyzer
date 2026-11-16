//! A synthetic vowel for the formant tests: a harmonic source through two-pole resonators.

use core::f64::consts::PI;

pub const RATE: u32 = 16_000;
/// Formant frequencies and bandwidths in Hz.
pub const FORMANTS: [(f64, f64); 3] = [(600.0, 120.0), (1_500.0, 150.0), (2_600.0, 200.0)];

/// `length` samples of a 150 Hz harmonic source (amplitudes 1/k) through the formants.
pub fn vowel(length: usize) -> Vec<f64> {
    let rate = f64::from(RATE);
    let mut signal: Vec<f64> = (0..length)
        .map(|index| {
            let t = index as f64 / rate;
            (1..=40)
                .map(|k| libm::sin(2.0 * PI * 150.0 * f64::from(k) * t) / f64::from(k))
                .sum()
        })
        .collect();
    for (frequency, bandwidth) in FORMANTS {
        let radius = libm::exp(-PI * bandwidth / rate);
        let a1 = 2.0 * radius * libm::cos(2.0 * PI * frequency / rate);
        let a2 = -radius * radius;
        let (mut y1, mut y2) = (0.0, 0.0);
        for sample in &mut signal {
            let y = *sample + a1 * y1 + a2 * y2;
            (y2, y1) = (y1, y);
            *sample = y;
        }
    }
    let peak = signal.iter().fold(0.0_f64, |m, s| m.max(s.abs()));
    signal.iter().map(|s| 0.5 * s / peak).collect()
}
