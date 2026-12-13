//! Uncalibrated SPL contour on a centered, pitch-dependent frame grid.

use crate::numeric::{mean, sum};
use crate::rounding::python_round;
use core::f64::consts::PI;

#[derive(Debug, Default)]
pub struct Intensity {
    pub mean_db: Option<f64>,
    pub first_time_s: f64,
    pub step_s: f64,
    pub values_db: Vec<f64>,
}

// Modified Bessel I0 via its power series. The common Kaiser denominator
// cancels when we divide by the sum of the weights.
fn kaiser(x: f64) -> f64 {
    // Public Kaiser-20 window shape parameter fitted to Parselmouth's intensity contour.
    let beta = 2.0 * PI * PI + 0.5;
    let z = 0.25 * beta * beta * (1.0 - x * x);
    let (mut term, mut total) = (1.0, 1.0);
    for k in 1..=40 {
        term *= z / f64::from(k * k);
        total += term;
        if term < total * f64::EPSILON {
            break;
        }
    }
    total
}

/// A 6.4-period Kaiser window every 0.8 periods, with local DC removed.
/// Returns an empty contour with no mean if the input cannot fill a window.
pub fn intensity(samples: &[f64], rate: u32, floor_hz: f64) -> Intensity {
    measure(samples, rate, floor_hz, true)
}

pub(crate) fn measure(samples: &[f64], rate: u32, floor_hz: f64, contour: bool) -> Intensity {
    let rate = f64::from(rate);
    let dx = 1.0 / rate;
    let duration = samples.len() as f64 * dx;
    let window = 6.4 / floor_hz;
    if !(0.0 < floor_hz && floor_hz < rate / 2.0 && duration >= window) {
        return Intensity::default();
    }
    let step_s = window / 8.0;
    let count = ((duration - window) / step_s) as usize + 1;
    let first_time_s = 0.5 * (duration - count as f64 * step_s) + 0.5 * step_s;
    let radius = 0.5 * window * rate;
    let half = radius as usize;
    let weights: Vec<_> = (0..=2 * half)
        .map(|i| kaiser((i as f64 - half as f64) / radius))
        .collect();
    let mut values_db = Vec::with_capacity(if contour { count } else { 0 });
    let mut total = 0.0;
    let mut valid = 0;
    for i in 0..count {
        let time = first_time_s + i as f64 * step_s;
        let center = ((time - 0.5 * dx) / dx + 0.5) as usize;
        let start = center.saturating_sub(half);
        let end = (center + half + 1).min(samples.len());
        let Some(frame @ [first, rest @ ..]) = samples.get(start..end) else {
            return Intensity::default();
        };
        let offset = half.saturating_sub(center);
        let Some(w) = weights.get(offset..offset + frame.len()) else {
            return Intensity::default();
        };
        let dc = if rest.iter().all(|x| x == first) {
            *first
        } else {
            mean(frame)
        };
        let energy: f64 = frame
            .iter()
            .zip(w)
            .map(|(x, a)| a * (x - dc) * (x - dc))
            .sum();
        let power = energy / sum(w) / 4e-10;
        let db = if power < 1e-30 {
            -300.0
        } else {
            10.0 * libm::log10(power)
        };
        if db.is_finite() {
            total += db;
            valid += 1;
        }
        if contour {
            values_db.push(db);
        }
    }
    Intensity {
        mean_db: (valid > 0).then(|| python_round(total / f64::from(valid), 2)),
        first_time_s,
        step_s,
        values_db,
    }
}
