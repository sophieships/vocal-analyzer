//! Local perturbation from a regularly sampled F0 contour. Pulse search follows the
//! published Sound & Pitch cross-correlation method, in fractional sample coordinates.
//!
//! Shimmer uses peak-to-peak cycle amplitudes (Horii, 1980). Each window
//! extends halfway to the adjacent pulses so a strong pulse belongs to one
//! cycle. Local shimmer is 100 times the mean absolute change
//! between neighboring amplitudes divided by their mean (Teixeira et al., 2013).

use crate::resampling::kaiser_sinc;
use crate::rounding::python_round;

#[derive(Debug, Default)]
pub struct Perturbation {
    pub jitter_local_percent: Option<f64>,
    pub shimmer_local_percent: Option<f64>,
}

fn vertex(left: f64, peak: f64, right: f64) -> f64 {
    if peak > left && peak >= right {
        0.5 * (left - right) / (left - 2.0 * peak + right)
    } else {
        0.0
    }
}

fn next_pulse(x: &[f64], at: f64, period: f64, direction: f64) -> Option<(f64, f64)> {
    let start = (at - period / 2.0).ceil() as usize;
    let end = (at + period / 2.0) as usize;
    let cycle = x.get(start..=end)?;
    let energy: f64 = cycle.iter().map(|v| v * v).sum();
    let mut best = 0.0;
    let mut shift = period;
    let (mut left, mut mid) = (0.0, 0.0);
    let low = (0.8 * period).floor() as usize;
    let high = (1.2 * period).ceil() as usize;
    for lag in low..=high {
        let offset = start.checked_add_signed(direction as isize * lag as isize)?;
        let other = x.get(offset..)?.get(..cycle.len())?;
        let mut dot = 0.0;
        let mut norm = 0.0;
        for (&a, &b) in cycle.iter().zip(other) {
            dot += a * b;
            norm += b * b;
        }
        let right = if norm > 0.0 && energy > 0.0 {
            dot / libm::sqrt(energy * norm)
        } else {
            0.0
        };
        if mid > best && mid > left && mid >= right {
            best = mid;
            shift = lag as f64 - 1.0;
            if lag > low + 1 {
                shift += vertex(left, mid, right);
            }
        }
        (left, mid) = (mid, right);
    }
    if mid > best {
        shift = high as f64;
        best = mid;
    }
    let next = at + direction * shift;
    next.is_finite().then_some((next, best))
}

fn pulses(x: &[f64], rate: f64, hz: &[f64], first: f64, hop: f64) -> Option<Vec<f64>> {
    let last = hz.len().checked_sub(1)?;
    let period = |at: f64| {
        let i = ((at - first) / hop).clamp(0.0, last as f64);
        let j = i as usize;
        let a = hz.get(j)?;
        let b = hz.get((j + 1).min(last))?;
        Some(rate / (a + (i - j as f64) * (b - a)))
    };
    let center = first + hop * last as f64 / 2.0;
    if !center.is_finite() || center < 0.0 || center >= x.len() as f64 {
        return None;
    }
    let radius = period(center)? / 2.0;
    let start = (center - radius).ceil() as usize;
    let end = x.len().min((center + radius) as usize + 1);
    let (offset, peak) = x
        .get(start..end)?
        .iter()
        .enumerate()
        .max_by(|(_, a), (_, b)| a.abs().total_cmp(&b.abs()))?;
    let i = start + offset;
    let seed = i as f64
        + vertex(
            x.get(i.saturating_sub(1))?.abs(),
            peak.abs(),
            x.get((i + 1).min(x.len() - 1))?.abs(),
        );
    // A non-finite vertex cannot advance the search or cross the run boundary.
    if !seed.is_finite() {
        return None;
    }
    let mut points = vec![seed];
    for dir in [-1.0, 1.0] {
        let mut at = seed;
        while let Some((next, score)) = next_pulse(x, at, period(at)?, dir) {
            let outside = (next - center).abs() > hop * hz.len() as f64 / 2.0;
            let threshold = if outside { 0.7 } else { 0.3 };
            if score > threshold {
                points.push(next);
            }
            if outside {
                break;
            }
            at = next;
        }
        if dir < 0.0 {
            points.reverse();
        }
    }
    Some(points)
}

// Refine both extrema on an 8x grid without upsampling the whole recording.
fn amplitude(x: &[f64], start: f64, end: f64, phases: &[Vec<f64>]) -> Option<f64> {
    let width = phases.first()?.len();
    let first = start.ceil() as usize;
    let cycle = x.get(first..=end as usize)?;
    let mut min = *cycle.first()?;
    let mut max = min;
    let (mut low, mut high) = (first, first);
    // Keep the first occurrence of each extreme on a plateau.
    for (offset, &sample) in cycle.iter().enumerate() {
        if sample < min {
            (low, min) = (first + offset, sample);
        }
        if sample > max {
            (high, max) = (first + offset, sample);
        }
    }
    for peak in [low, high] {
        for i in peak.saturating_sub(1)..=peak {
            let Some(offset) = (i + 1).checked_sub(width / 2) else {
                continue;
            };
            let Some(samples) = x.get(offset..offset + width) else {
                continue;
            };
            for (j, taps) in phases.iter().enumerate() {
                let at = i as f64 + (j + 1) as f64 / 8.0;
                if (start..=end).contains(&at) {
                    let value = samples.iter().zip(taps).map(|(a, b)| a * b).sum();
                    min = min.min(value);
                    max = max.max(value);
                }
            }
        }
    }
    Some(max - min)
}

#[derive(Default)]
struct Variation {
    sum: f64,
    count: usize,
    difference: f64,
    pairs: usize,
}

impl Variation {
    fn include(&mut self, value: f64) {
        self.sum += value;
        self.count += 1;
    }

    fn compare(&mut self, a: f64, b: f64) {
        self.difference += (a - b).abs();
        self.pairs += 1;
    }

    fn percent(&self) -> Option<f64> {
        (self.pairs > 0 && self.sum > 0.0).then(|| {
            python_round(
                100.0 * (self.difference / self.pairs as f64) / (self.sum / self.count as f64),
                3,
            )
        })
    }
}

/// `first_s` is the first frame center. Zero or missing F0 splits voiced runs.
/// A run with no finite seed contributes no pulses. Each measure needs a
/// valid pair and a positive mean, otherwise it is unavailable.
pub fn perturbation(x: &[f64], rate: f64, f0: &[f64], first_s: f64, hop_s: f64) -> Perturbation {
    let mut jitter = Variation::default();
    let mut shimmer = Variation::default();
    let hop = hop_s * rate;
    if !hop.is_finite() || hop <= 0.0 || !first_s.is_finite() || !(1.0..=192000.0).contains(&rate) {
        return Perturbation::default();
    }
    let voiced = |&f: &f64| (50.0..=10000.0).contains(&f) && f <= rate / 4.0;
    let phases: Vec<_> = (1..8)
        .map(|i| kaiser_sinc(1.0, f64::from(i) / 8.0, 16.0))
        .collect();
    // PCM sample zero is centered half a sample after the start of the sound.
    let mut first = first_s * rate - 0.5;
    for run in f0.chunk_by(|a, b| voiced(a) == voiced(b)) {
        let start = first;
        first += hop * run.len() as f64;
        if !run.first().is_some_and(voiced) || start > x.len() as f64 || first < 0.0 {
            continue;
        }
        let Some(points) = pulses(x, rate, run, start, hop) else {
            continue;
        };
        let mut previous = None::<f64>;
        for &[left, center, right] in points.array_windows::<3>() {
            let (a, b) = (center - left, right - center);
            let valid =
                a.min(b) >= 0.0001 * rate && a.max(b) <= 0.02 * rate && a.max(b) <= 1.3 * a.min(b);
            if !valid {
                previous = None;
                continue;
            }
            let Some(amp) = amplitude(x, (left + center) / 2.0, (center + right) / 2.0, &phases)
            else {
                previous = None;
                continue;
            };
            if previous.is_none() {
                jitter.include(a);
            }
            jitter.include(b);
            jitter.compare(a, b);
            if let Some(prev) = previous
                && amp.max(prev) <= 1.6 * amp.min(prev)
            {
                shimmer.compare(prev, amp);
            }
            shimmer.include(amp);
            previous = Some(amp);
        }
    }
    Perturbation {
        jitter_local_percent: jitter.percent(),
        shimmer_local_percent: shimmer.percent(),
    }
}

#[test]
fn nonfinite_seed_at_the_last_sample_has_no_pulse_pairs() {
    let mut x = [0.0; 16];
    x[15] = f64::INFINITY;
    let result = perturbation(&x, 16000.0, &[200.0], 0.0005, 0.01);
    assert_eq!(result.jitter_local_percent, None);
    assert_eq!(result.shimmer_local_percent, None);
}

#[test]
fn fractional_period_sine_has_negligible_shimmer() {
    let x: Vec<_> = (0..16000)
        .map(|i| libm::sin(std::f64::consts::TAU * 173.0 * f64::from(i) / 16000.0))
        .collect();
    let result = perturbation(&x, 16000.0, &[173.0; 100], 0.005, 0.01);
    assert!(result.shimmer_local_percent.unwrap() < 0.15);
}

#[test]
fn adjacent_pulses_keep_their_own_gain() {
    let x: Vec<_> = (0..32000)
        .map(|i| {
            let phase = f64::from(i) * 175.0 / 16000.0;
            let t = phase.fract() - 0.5;
            let gain = if (phase as usize).is_multiple_of(2) {
                0.983
            } else {
                1.017
            };
            gain * libm::exp(-100.0 * t * t) * libm::cos(std::f64::consts::TAU * 7.0 * t)
        })
        .collect();
    let result = perturbation(&x, 16000.0, &[175.0; 200], 0.005, 0.01);
    assert!((result.shimmer_local_percent.unwrap() - 3.4).abs() < 0.02);
}
