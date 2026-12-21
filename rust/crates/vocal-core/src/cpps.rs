//! Smoothed cepstral peak prominence (Hillenbrand & Houde, 1996;
//! Heman-Ackah et al., 2003). The smoothing and peak search follow Buckley,
//! Abur & Stepp (2023), with the exponential trend removed before smoothing
//! as specified in engine/voice_quality.py. All quefrencies below are in samples.

mod filter;

use core::f64::consts::{PI, TAU};
use std::collections::{BTreeMap, VecDeque};

use crate::fft::{irfft, rfft};
use crate::memo::{Caches, with_caches};
use crate::numeric::{mean, sinc};
use crate::rounding::python_round;

const RATE: usize = 10_000;
const WINDOW: usize = RATE / 10;
const STEP: usize = RATE / 500;
const FIRST: usize = RATE.div_ceil(330);
const LAST: usize = RATE / 60;

/// Space for the input and the zero padding on both sides of the filter.
pub fn input_capacity(len: usize) -> Option<usize> {
    len.checked_add(2 * WINDOW)?.checked_next_power_of_two()
}

/// Mean CPPS in dB for mono PCM, or None for missing or undefined measurements.
/// The filter reuses the input padded to a power of two. Scratch includes
/// 65,536-point FFT blocks, cached interpolation kernels and FFT plans,
/// one PCM window and at most seven power cepstra.
pub fn extract_cpps(mut samples: Vec<f64>, sample_rate_hz: u32) -> Option<f64> {
    if !(8_000..=192_000).contains(&sample_rate_hz) || samples.iter().any(|x| !x.is_finite()) {
        return None;
    }
    let rate = f64::from(sample_rate_hz);
    let duration = samples.len() as f64 * (1.0 / rate);
    let len = libm::round(duration * RATE as f64) as usize;
    if len <= 32 {
        return None; // No FFT bin in the pitch search interval.
    }
    let frames = 1 + ((duration - 0.1).max(0.0) / 0.002) as usize;
    let width = len.min(WINDOW);
    let sample_origin = if sample_rate_hz == RATE as u32 {
        0.00005
    } else {
        0.5 * (samples.len() as f64 / rate - (len - 1) as f64 / RATE as f64)
    };
    let first_time = duration * 0.5 - frames as f64 * 0.001 + 0.001;
    // Include one leading zero. On short clips rounding a half-sample
    // tie can put the start of a window just before the first sample.
    let starts = (0..frames).map(|i| {
        if frames > 5000 {
            // The chunked reference always takes the later sample on ties.
            return 1 + (len - width - (frames - 1) * STEP) / 2 + i * STEP;
        }
        // Round the time once, as native arm64 Praat does on window ties.
        let time = libm::fma(i as f64, 0.002, first_time);
        let position = (time - 0.5 * duration.min(0.1) - sample_origin) / 0.0001;
        libm::floor(position + 1.5) as usize
    });
    let count = samples.len();
    let samples = if sample_rate_hz as usize > RATE {
        samples.resize(input_capacity(count)?, 0.0);
        samples.copy_within(..count, WINDOW);
        samples.get_mut(..WINDOW)?.fill(0.0);
        with_caches(&mut Caches::default(), || {
            filter::low_pass(&mut samples, sample_rate_hz as usize)
        })?;
        samples.get(WINDOW..WINDOW + count)?
    } else {
        samples.as_slice()
    };
    let input = resample(samples, sample_rate_hz as usize, len, sample_origin);
    let alpha = libm::exp(-TAU * 50.0 / RATE as f64);
    let mut previous = 0.0;
    let pcm = input.map(|sample| {
        let emphasized = sample - alpha * previous;
        previous = sample;
        emphasized
    });
    let padded = core::iter::once(0.0).chain(pcm);
    with_caches(&mut Caches::default(), || analyze(padded, width, starts))
}

const DEPTH: usize = 50;

fn weights(depth: usize, fraction: f64) -> Vec<f64> {
    (0..2 * depth)
        .map(|i| {
            let x = (i + 1) as f64 - depth as f64 - fraction;
            let radius = depth as f64 + if x < 0.0 { fraction } else { 1.0 - fraction };
            sinc(x) * (0.5 + 0.5 * libm::cos(PI * x / radius))
        })
        .collect()
}

fn resample(
    samples: &[f64],
    rate: usize,
    len: usize,
    origin: f64,
) -> impl Iterator<Item = f64> + '_ {
    let dx = 1.0 / rate as f64;
    let mut phases = BTreeMap::new();
    // A missing interpolation tap ends the stream. Analysis requires every
    // sample in a window, including the first one after the initial skip.
    (0..len)
        .map_while(move |i| {
            if rate == RATE {
                return samples.get(i).copied();
            }
            // Zero-based continuous sample coordinate for the 10 kHz target grid.
            let position = (origin + i as f64 * 0.0001 - 0.5 * dx) / dx;
            let whole = libm::floor(position);
            let fraction = position - whole;
            let center = whole as isize;
            let j = center.clamp(0, samples.len() as isize - 1) as usize;
            let depth = DEPTH.min(j + 1).min(samples.len() - 1 - j);
            if depth == 0 || center < 0 || fraction == 0.0 {
                return samples.get(j).copied();
            }
            if depth == 1 {
                return Some((1.0 - fraction) * samples.get(j)? + fraction * samples.get(j + 1)?);
            }
            if depth == 2 {
                // Cubic Hermite interpolation with centered slopes at the last
                // pair of samples with a neighbor on both sides.
                let &[a, b, c, d] = samples.get(j - 1..)?.first_chunk::<4>()?;
                let t = fraction;
                let u = 1.0 - t;
                return Some(
                    b * u * u * (1.0 + 2.0 * t)
                        + c * t * t * (1.0 + 2.0 * u)
                        + 0.5 * t * u * (u * (c - a) - t * (d - b)),
                );
            }
            let short;
            let taps = if depth < DEPTH {
                short = weights(depth, fraction);
                &short
            } else {
                if phases.len() == RATE {
                    phases.clear();
                }
                phases
                    .entry(fraction.to_bits())
                    .or_insert_with(|| weights(depth, fraction))
            };
            Some(
                samples
                    .get(j + 1 - depth..=j + depth)?
                    .iter()
                    .zip(taps)
                    .map(|(x, w)| x * w)
                    .sum(),
            )
        })
        .fuse()
}

fn analyze(
    mut pcm: impl Iterator<Item = f64>,
    width: usize,
    mut starts: impl ExactSizeIterator<Item = usize>,
) -> Option<f64> {
    let frames = starts.len();
    let mut start = starts.next()?;
    let mut window: Vec<_> = pcm.by_ref().skip(start).take(width).collect();
    if window.len() != width {
        return None;
    }
    let edge = libm::exp(-12.0);
    let weights: Vec<_> = (0..width)
        .map(|i| {
            let x = (i as f64 + 0.5 - width as f64 / 2.0) / (width + 1) as f64;
            (libm::exp(-48.0 * x * x) - edge) / (1.0 - edge)
        })
        .collect();
    let n = width.next_power_of_two();
    let log_q: Vec<_> = (0..=n / 2)
        .map(|i| libm::log((i as f64).max(0.5)))
        .collect();
    let mut recent = VecDeque::with_capacity(7);
    let mut total = 0.0;
    for i in 0..frames {
        let lo = i.saturating_sub(3);
        if i > 3 {
            recent.pop_front();
        }
        while lo + recent.len() < (i + 4).min(frames) {
            if !recent.is_empty() {
                let next = starts.next()?;
                let hop = next.checked_sub(start)?;
                let keep = width.checked_sub(hop)?;
                start = next;
                window.copy_within(hop.., 0);
                for x in window.get_mut(keep..)? {
                    *x = pcm.next()?;
                }
            }
            // Even a one-ulp DC residual has a shaped spectrum after windowing.
            let (&first, rest) = window.split_first()?;
            let avg = if rest.iter().all(|&x| x == first) {
                first
            } else {
                mean(&window)
            };
            let signal: Vec<_> = window
                .iter()
                .zip(&weights)
                .map(|(x, w)| (x - avg) * w)
                .collect();
            recent.push_back(power_cepstrum(&signal, n, &log_q)?);
        }
        let smoothed = smooth(&recent, i - lo)?;
        total += prominence(&smoothed, &log_q)?;
    }
    let db = total / frames as f64;
    (db.is_finite() && db > 0.0).then(|| python_round(db, 2))
}

fn power_cepstrum(signal: &[f64], n: usize, log_q: &[f64]) -> Option<Vec<f64>> {
    let mut spectrum = rfft(signal, n).ok()?;
    for z in &mut spectrum {
        z.re = libm::log((z.re * z.re + z.im * z.im) / (RATE * RATE) as f64 + 1e-300);
        z.im = 0.0;
    }
    let mut db = irfft(&spectrum, n).ok()?;
    db.truncate(log_q.len());
    for c in &mut db {
        let amp = *c * RATE as f64;
        *c = 10.0 * libm::log10(amp * amp + 1e-30);
    }
    let (slope, intercept) = trend(&db, log_q)?;
    for (x, q) in db.iter_mut().zip(log_q) {
        let residual = *x - (slope * q + intercept);
        *x = libm::exp(residual.max(0.0) * core::f64::consts::LN_10 / 10.0);
    }
    Some(db)
}

// A 1 ms to 0 s fit interval has reversed endpoints, selecting the full
// positive axis. The incomplete Theil estimator pairs the two halves of
// that axis, then fits the intercept by the median residual.
fn trend(db: &[f64], log_q: &[f64]) -> Option<(f64, f64)> {
    let db = db.get(1..)?;
    let log_q = log_q.get(1..)?;
    if db.len() != log_q.len() || db.len() < 2 || !db.len().is_multiple_of(2) {
        return None;
    }
    let half = db.len() / 2;
    let (low, high) = db.split_at(half);
    let (q_low, q_high) = log_q.split_at(half);
    let mut work = [0.0; WINDOW.next_power_of_two() / 2];
    let work = work.get_mut(..db.len())?;
    let slopes = work.get_mut(..half)?;
    let db_pairs = low.iter().zip(high);
    let q_pairs = q_low.iter().zip(q_high);
    for ((out, (a, b)), (qa, qb)) in slopes.iter_mut().zip(db_pairs).zip(q_pairs) {
        *out = (b - a) / (qb - qa);
    }
    let slope = middle_pair(slopes);
    for ((out, x), q) in work.iter_mut().zip(db).zip(log_q) {
        *out = x - slope * q;
    }
    Some((slope, middle_pair(work)))
}

// Both fits use even, power-of-two sample counts. Select the middle
// order statistics in place to avoid sorting four arrays per frame.
fn middle_pair(values: &mut [f64]) -> f64 {
    let (below, hi, _) = values.select_nth_unstable_by(values.len() / 2, f64::total_cmp);
    let lo = below.iter().copied().fold(f64::NEG_INFINITY, f64::max);
    (lo + *hi) * 0.5
}

fn smooth(recent: &VecDeque<Vec<f64>>, center: usize) -> Option<Vec<f64>> {
    // Integrate piecewise-linear power over 10 ms. A half-step at
    // each end puts 1/8 of a frame on the outer neighbor.
    let mut power = vec![0.0; recent.front()?.len()];
    let mut mass = 0.0;
    for (i, frame) in recent.iter().enumerate() {
        let weight = match i.abs_diff(center) {
            3 => 0.125,
            2 if i != 0 && i + 1 != recent.len() => 0.875,
            _ => 1.0,
        };
        for (p, x) in power.iter_mut().zip(frame) {
            *p += weight * x;
        }
        mass += weight;
    }
    // 1 ms spans ten bin intervals. Truncate both integrals at data edges.
    let mut smoothed = Vec::with_capacity(power.len());
    for i in 0..power.len() {
        let lo = i.saturating_sub(5);
        let hi = (i + 5).min(power.len() - 1);
        let [left, interior @ .., right] = power.get(lo..=hi)? else {
            return None;
        };
        let area = (left + right) * 0.5 + interior.iter().sum::<f64>();
        smoothed.push(10.0 * libm::log10(area / ((hi - lo) as f64 * mass)));
    }
    Some(smoothed)
}

fn prominence(db: &[f64], log_q: &[f64]) -> Option<f64> {
    let mut peak = f64::NEG_INFINITY;
    let mut position = 0.0;
    for (i, mut height) in db.iter().copied().enumerate().take(LAST + 1).skip(FIRST) {
        let mut delta = 0.0;
        // The final bin is eligible even when it has no right neighbor for interpolation.
        if let Some(&[left, _, right]) = db.get(i - 1..=i + 1)
            && height > left
            && height >= right
        {
            let diff = right - left;
            delta = 0.5 * diff / (2.0 * height - left - right);
            height += 0.25 * diff * delta;
        }
        if height > peak {
            peak = height;
            position = i as f64 + delta;
        }
    }
    // The 0.05 harmonic tolerance affects the separate noise ratio only.
    let (slope, intercept) = trend(db, log_q)?;
    Some(peak - (slope * libm::log(position) + intercept))
}
