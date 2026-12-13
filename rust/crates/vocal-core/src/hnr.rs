//! Normalized short-time autocorrelation HNR (Boersma, 1993).
//! One pitch-floor period of support at every lag, advanced every 10 ms.

use crate::fft::{Complex, irfft, rfft};
use crate::memo::{Caches, with_caches};
use crate::numeric::{mean, sinc};
use crate::rounding::python_round;
use core::f64::consts::PI;

fn peak(samples: &[f64], dc: f64) -> f64 {
    samples.iter().fold(0.0_f64, |a, x| a.max((x - dc).abs()))
}

fn correlate(reference: &[Complex], signal: &[f64], n: usize) -> Option<Vec<f64>> {
    let mut spectrum = rfft(signal, n).ok()?;
    if spectrum.len() != reference.len() {
        return None;
    }
    for (bin, r) in spectrum.iter_mut().zip(reference) {
        *bin = *bin * r.conj();
    }
    irfft(&spectrum, n).ok()
}

// A parabolic lag estimate and Hann-windowed sinc interpolation avoid
// measuring the sampling grid's fractional-period error as noise.
fn strength(r: &[f64]) -> Option<f64> {
    let (i, at, delta, _) = r
        .array_windows::<3>()
        .enumerate()
        .skip(1) // The first eligible center is lag two.
        .filter_map(|(offset, &[left, at, right])| {
            if !(at > 0.0 && at > left && at >= right) {
                return None;
            }
            let diff = right - left;
            let delta = 0.5 * diff / (2.0 * at - left - right);
            Some((offset + 1, at, delta, at + 0.25 * delta * diff))
        })
        .max_by(|a, b| a.3.total_cmp(&b.3))?;
    let radius = 192.min(i).min(r.len() - 1 - i);
    let mut value = 0.0;
    let mut weight = 0.0;
    for (j, x) in r.get(i - radius..=i + radius)?.iter().enumerate() {
        let d = j as f64 - radius as f64 - delta;
        let w = sinc(d) * (1.0 + libm::cos(PI * (d / radius as f64).clamp(-1.0, 1.0)));
        value += w * x;
        weight += w;
    }
    // Reflect interpolation overshoot around unity. Limit exact periodicity
    // to 100 dB so a noiseless frame cannot make the mean infinite.
    let interpolated = value / weight;
    Some(
        interpolated
            .min(1.0 / interpolated)
            .max(at)
            .min(1.0 - 1e-10),
    )
}

/// Mean over audible frames. Scratch space depends on the pitch floor and
/// sample rate only. No per-frame history is retained.
pub fn hnr_db(samples: &[f64], rate: u32, floor_hz: f64) -> Option<f64> {
    let rate = f64::from(rate);
    let duration = samples.len() as f64 / rate;
    let span = 2.0 / floor_hz;
    if !(floor_hz > 0.0 && floor_hz <= rate / 4.0 && duration >= span) {
        return None;
    }
    let (&first_sample, rest) = samples.split_first()?;
    let global = peak(samples, mean(samples));
    if global == 0.0 || rest.iter().all(|&x| x == first_sample) {
        return None;
    }
    let period = (rate / floor_hz) as usize;
    let frame_len = period.checked_mul(2)?;
    let last_start = samples.len().checked_sub(frame_len)?;
    let n = frame_len.checked_next_power_of_two()?;
    let count = ((duration - span) / 0.01) as usize + 1;
    let first = 0.5 * (duration - (count - 1) as f64 * 0.01);
    // For a Gaussian g, g(t-lag/2)g(t+lag/2) / g(t)^2 is constant in t.
    // Dividing by the Gaussian autocorrelation therefore leaves g(t)^2
    // as the common weight in the cross product and both local powers.
    let weights: Vec<_> = (0..period)
        .map(|i| {
            // Half-width of 2 periods keeps edge attenuation gentle over one base period.
            let u = ((i as f64 + 0.5) / period as f64 - 0.5) / 2.0;
            libm::exp(-u * u)
        })
        .collect();
    with_caches(&mut Caches::default(), || {
        let window = rfft(&weights, n).ok()?;
        let mut total = 0.0;
        let mut valid = 0;
        for i in 0..count {
            let time = first + i as f64 * 0.01;
            let start = ((time - span / 2.0) * rate - 0.5) as usize;
            let start = start.min(last_start);
            let frame = samples.get(start..start + frame_len)?;
            let dc = mean(frame);
            let level = peak(frame.get(period / 2..period / 2 + period)?, dc) / global;
            if level <= 0.1 {
                continue;
            }
            let x: Vec<_> = frame.iter().map(|v| v - dc).collect();
            let (base, _) = x.split_at(period);
            let reference: Vec<_> = base.iter().zip(&weights).map(|(v, w)| v * w).collect();
            let spectrum = rfft(&reference, n).ok()?;
            let mut ac = correlate(&spectrum, &x, n)?;
            let squares: Vec<_> = x.iter().map(|v| v * v).collect();
            let power = correlate(&window, &squares, n)?;
            let ac = ac.get_mut(..=period)?;
            let power = power.get(..=period)?;
            let zero_lag = *power.first()?;
            for (r, p) in ac.iter_mut().zip(power) {
                *r /= libm::sqrt(zero_lag * p);
            }
            // Between 10% and 20% of peak amplitude require stronger
            // periodicity as the signal approaches the silence threshold.
            if let Some(r) = strength(ac).filter(|r| r + level / 0.1 > 2.0) {
                total += 10.0 * libm::log10(r / (1.0 - r));
                valid += 1;
            }
        }
        (valid > 0).then(|| python_round(total / f64::from(valid), 1))
    })
}
