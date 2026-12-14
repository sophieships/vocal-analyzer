//! Pool harmonic positions and relative levels over recent voiced frames.

use vocal_core::{fft::rfft, numeric};

const FIRST_HZ: f64 = 100.0;
const STEP_HZ: f64 = 20.0;
const KNOTS: usize = 276;
const BINS: usize = 161;

// Each knot accumulates weight, weighted frequency and weighted relative dB.
type Moments = [[f64; 3]; KNOTS];
const EMPTY: Moments = [[0.0; 3]; KNOTS];

pub(super) struct Envelope {
    rate: f64,
    grid: [f64; BINS],
    decay: f64,
    expired: f64,
    history: Vec<Moments>,
    next: usize,
    totals: Moments,
}

impl Envelope {
    pub(super) fn new(rate: u32, history: usize) -> Self {
        assert!(rate >= 16_000 && rate.is_multiple_of(100));
        assert!(matches!(history, 1 | 9));
        let decay = libm::exp(-0.020 / 0.080);
        let start = libm::log10(250.0);
        let step = (libm::log10(5000.0) - start) / (BINS - 1) as f64;
        let mut grid = std::array::from_fn(|i| libm::pow(10.0, start + step * i as f64));
        grid[0] = 250.0;
        grid[BINS - 1] = 5000.0;
        Self {
            rate: f64::from(rate),
            grid,
            decay,
            expired: libm::pow(decay, history as f64),
            history: vec![EMPTY; history],
            next: 0,
            totals: EMPTY,
        }
    }

    pub(super) fn observe(
        &mut self,
        pcm: &[f64],
        center: usize,
        pitch: Option<f64>,
    ) -> Option<[f64; BINS]> {
        let Some(frame) = pitch.and_then(|hz| harmonics(pcm, self.rate, center, hz)) else {
            self.history.fill(EMPTY);
            self.totals = EMPTY;
            return None;
        };
        let oldest = &mut self.history[self.next];
        for ((total, old), &new) in self
            .totals
            .as_flattened_mut()
            .iter_mut()
            .zip(oldest.as_flattened_mut())
            .zip(frame.as_flattened())
        {
            *total = self.decay * *total - self.expired * *old + new;
            *old = new;
        }
        self.next = (self.next + 1) % self.history.len();
        Some(self.interpolate())
    }

    fn interpolate(&self) -> [f64; BINS] {
        let mut points = Vec::with_capacity(KNOTS);
        let mut previous = f64::NEG_INFINITY;
        for &[weight, frequency, level] in &self.totals {
            if weight > 1e-6 {
                // Neighboring knots can describe the same isolated partial.
                let hz = frequency / weight;
                if hz - previous > 1e-6 {
                    points.push((hz, level / weight));
                }
                previous = hz;
            }
        }
        let mut i = 0;
        self.grid.map(|hz| {
            while i + 1 < points.len() && points[i + 1].0 <= hz {
                i += 1;
            }
            let (x, y) = points[i];
            if hz <= x || i + 1 == points.len() {
                return y;
            }
            let (x1, y1) = points[i + 1];
            y + (y1 - y) / (x1 - x) * (hz - x)
        })
    }
}

fn harmonics(pcm: &[f64], rate: f64, center: usize, pitch: f64) -> Option<Moments> {
    if !(75.0..=600.0).contains(&pitch) {
        return None;
    }
    let half = (rate * (2.5 / pitch).clamp(0.0125, 0.025)).round_ties_even() as usize;
    let samples = pcm.get(center.checked_sub(half)?..center.checked_add(half)?)?;
    let rms = (samples.iter().map(|x| x * x).sum::<f64>() / samples.len() as f64).sqrt();
    if rms < 1e-4 {
        return None;
    }
    let rms_db = 20.0 * libm::log10(rms);
    let mut window = numeric::hanning(samples.len());
    let scale = 2.0 / numeric::sum(&window);
    for (w, sample) in window.iter_mut().zip(samples) {
        *w *= sample;
    }
    let size = (2 * samples.len()).next_power_of_two();
    let step = rate / size as f64;
    let amplitude: Vec<_> = rfft(&window, size)
        .unwrap()
        .into_iter()
        .map(|z| libm::hypot(z.re, z.im) * scale)
        .collect();
    let floor = amplitude.iter().copied().fold(0.0, f64::max) * libm::pow(10.0, -75.0 / 20.0);
    let radius = ((0.2 * pitch / step).round_ties_even() as usize).max(1);
    let mut moments = EMPTY;
    let mut count = 0;
    for k in 1..=(5500.0 / pitch) as usize {
        let bin = (k as f64 * pitch / step).round_ties_even() as usize;
        let lo = bin - radius;
        let mut peak = lo;
        for i in lo + 1..=bin + radius {
            if amplitude[i] > amplitude[peak] {
                peak = i;
            }
        }
        let [a, b, c] = [amplitude[peak - 1], amplitude[peak], amplitude[peak + 1]];
        if b < floor || b <= a || b < c {
            continue;
        }
        let [left, middle, right] = [a, b, c].map(|v| 20.0 * libm::log10(v.max(1e-15)));
        let delta = 0.5 * (left - right) / (left - 2.0 * middle + right);
        let hz = step * (peak as f64 + delta);
        let db = middle - 0.25 * (left - right) * delta - rms_db;
        add_peak(&mut moments, hz, db);
        count += 1;
    }
    (count >= 6).then_some(moments)
}

fn add_peak(moments: &mut Moments, hz: f64, db: f64) {
    // Only knots within three standard deviations receive any support.
    let lo = ((hz - 90.0 - FIRST_HZ) / STEP_HZ).floor() as usize;
    let hi = ((hz + 90.0 - FIRST_HZ) / STEP_HZ).ceil() as usize;
    for (i, knot) in moments.iter_mut().enumerate().take(hi + 1).skip(lo) {
        let distance = (hz - (FIRST_HZ + i as f64 * STEP_HZ)) / 30.0;
        if distance.abs() > 3.0 {
            continue;
        }
        let weight = libm::exp(-0.5 * (distance * distance));
        knot[0] += weight;
        knot[1] += weight * hz;
        knot[2] += weight * db;
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn impulse_train_levels_decay_expire_and_reset() {
        let mut frame = [0.0; 400];
        for sample in frame.iter_mut().step_by(64) {
            *sample = 1.0;
        }
        let mut envelope = Envelope::new(16_000, 9);
        let check = |envelope: &mut Envelope, samples: &[f64], db: f64| {
            let levels = envelope.observe(samples, 200, Some(250.0)).unwrap();
            assert!(levels.iter().all(|v| (v - db).abs() < 1e-9));
        };
        check(&mut envelope, &frame, -12.5449301298);
        // The first pulse contributes to RMS but vanishes under the Hann window.
        frame[0] = 0.0;
        check(&mut envelope, &frame, -12.1685710104);
        for _ in 0..7 {
            envelope.observe(&frame, 200, Some(250.0)).unwrap();
        }
        check(&mut envelope, &frame, -11.8754622335);
        assert!(envelope.observe(&frame, 200, None).is_none());
        frame[0] = 1.0;
        check(&mut envelope, &frame, -12.5449301298);
    }
}
