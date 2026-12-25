//! Generated audio with known content, from a fixed seed so a failure repeats.

use core::f64::consts::{PI, TAU};

/// SplitMix64, small enough to read and the same on every target.
#[derive(Debug, Clone)]
pub struct Rng(u64);

impl Rng {
    pub fn new(seed: u64) -> Self {
        Self(seed)
    }

    pub fn next(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9E37_79B9_7F4A_7C15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        z ^ (z >> 31)
    }

    /// Uniform in `[0, 1)`.
    pub fn unit(&mut self) -> f64 {
        (self.next() >> 11) as f64 / (1_u64 << 53) as f64
    }

    /// Uniform in `low..high`.
    pub fn below(&mut self, low: usize, high: usize) -> usize {
        low + (self.next() % (high - low) as u64) as usize
    }
}

pub fn samples_in(seconds: f64, rate: u32) -> usize {
    libm::round(seconds * f64::from(rate)) as usize
}

pub fn tone(hz: f64, amplitude: f64, seconds: f64, rate: u32) -> Vec<f64> {
    (0..samples_in(seconds, rate))
        .map(|n| amplitude * libm::sin(TAU * hz * n as f64 / f64::from(rate)))
        .collect()
}

pub fn square(hz: f64, amplitude: f64, seconds: f64, rate: u32) -> Vec<f64> {
    tone(hz, 1.0, seconds, rate)
        .iter()
        .map(|s| if *s >= 0.0 { amplitude } else { -amplitude })
        .collect()
}

/// White noise, uniform in `±amplitude`.
pub fn noise(seed: u64, amplitude: f64, seconds: f64, rate: u32) -> Vec<f64> {
    let mut rng = Rng::new(seed);
    (0..samples_in(seconds, rate))
        .map(|_| amplitude * (2.0 * rng.unit() - 1.0))
        .collect()
}

/// A steady voice: a pulse train at `f0_hz` through resonances at 600, 1500 and 2600 Hz,
/// with its peak at `peak`.
pub fn voice(f0_hz: f64, peak: f64, seconds: f64, rate: u32) -> Vec<f64> {
    let fs = f64::from(rate);
    let mut phase = 0.0;
    let mut signal: Vec<f64> = (0..samples_in(seconds, rate))
        .map(|_| {
            phase += f0_hz / fs;
            if phase >= 1.0 {
                phase -= 1.0;
                return 1.0;
            }
            0.0
        })
        .collect();
    for (frequency, bandwidth) in [(600.0, 90.0), (1_500.0, 110.0), (2_600.0, 160.0)] {
        let radius = libm::exp(-PI * bandwidth / fs);
        let a1 = 2.0 * radius * libm::cos(TAU * frequency / fs);
        let a2 = -radius * radius;
        let (mut y1, mut y2) = (0.0, 0.0);
        for sample in &mut signal {
            let y = *sample + a1 * y1 + a2 * y2;
            (y2, y1) = (y1, y);
            *sample = y;
        }
    }
    scale_to_peak(&mut signal, peak);
    signal
}

pub fn scale_to_peak(signal: &mut [f64], peak: f64) {
    let max = signal.iter().fold(0.0_f64, |m, s| m.max(s.abs()));
    if max > 0.0 {
        for sample in signal {
            *sample *= peak / max;
        }
    }
}

pub fn offset(signal: &[f64], constant: f64) -> Vec<f64> {
    signal.iter().map(|s| s + constant).collect()
}

pub fn clip(signal: &[f64], gain: f64) -> Vec<f64> {
    signal.iter().map(|s| (s * gain).clamp(-1.0, 1.0)).collect()
}

pub fn narrow(signal: &[f64]) -> Vec<f32> {
    signal.iter().map(|s| *s as f32).collect()
}

/// Cut points for `len` samples: nothing, then 1 to `longest` samples at a time.
pub fn random_cuts(seed: u64, len: usize, longest: usize) -> Vec<usize> {
    let mut rng = Rng::new(seed);
    let mut cuts = Vec::new();
    let mut left = len;
    while left > 0 {
        let cut = rng.below(0, longest + 1).min(left);
        cuts.push(cut);
        left -= cut;
    }
    cuts
}

/// `x` in pieces of the given lengths.
pub fn split<'a, T>(x: &'a [T], cuts: &[usize]) -> impl Iterator<Item = &'a [T]> {
    let mut rest = x;
    cuts.iter().map(move |cut| {
        let (chunk, tail) = rest.split_at(*cut);
        rest = tail;
        chunk
    })
}
