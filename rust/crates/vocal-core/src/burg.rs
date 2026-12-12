//! Saved formants from the Burg forward/backward prediction error recursion
//! (Burg, 1975; Childers, 1978). The Gaussian's 25 ms effective width uses 50 ms of PCM.

use crate::InvalidArgument;
use crate::formant_peaks::pole_bandwidth_hz;
use crate::resampling::SavedSignal;
use crate::roots::roots;
use core::f64::consts::TAU;

const HOP: f64 = 0.01;
const WINDOW: f64 = 0.05;

/// Rows are time in seconds, F1–F5 and their bandwidths in Hz. A missing pair is zero.
pub type Frame = [f64; 11];

pub fn track(
    samples: &[f64],
    sample_rate: u32,
    ceiling: u32,
    formants: usize,
) -> Result<Vec<Frame>, InvalidArgument> {
    let mut plan = Plan::new(samples.len(), sample_rate, ceiling, formants)?;
    plan.audio.seconds = samples.len().div_ceil(sample_rate as usize);
    let mut frames = Vec::new();
    if !samples.is_empty() {
        plan.append(samples, &mut frames)?;
    }
    Ok(frames)
}

/// A single frame grid for either whole or overlapping input slices.
#[derive(Debug)]
pub struct Plan {
    total: usize,
    sample_rate: u32,
    rate: u32,
    order: usize,
    audio: SavedSignal,
    count: usize,
    pub(crate) emitted: usize,
}

impl Plan {
    pub fn new(
        total: usize,
        sample_rate: u32,
        ceiling: u32,
        formants: usize,
    ) -> Result<Self, InvalidArgument> {
        if !(8000..=192000).contains(&sample_rate)
            || !(1000..=16000).contains(&ceiling)
            || !(1..=5).contains(&formants)
        {
            return Err(InvalidArgument(
                "invalid Burg sample rate, ceiling or formant count",
            ));
        }
        let rate = 2 * ceiling;
        let audio = SavedSignal::new(total, sample_rate, rate);
        let len = audio.len;
        let dx = 1.0 / f64::from(rate);
        let count = if len < (WINDOW / dx).round() as usize {
            0
        } else {
            1 + ((len as f64 * dx - WINDOW) / HOP) as usize
        };
        Ok(Self {
            total,
            sample_rate,
            rate,
            order: 2 * formants,
            audio,
            count,
            emitted: 0,
        })
    }

    pub fn input(&self) -> Option<core::ops::Range<usize>> {
        self.audio.input()
    }

    pub fn append(
        &mut self,
        samples: &[f64],
        frames: &mut Vec<Frame>,
    ) -> Result<(), InvalidArgument> {
        let mut audio = self.audio.take(samples)?;
        let len = self.audio.len;
        let rate = self.rate;
        let sample_rate = self.sample_rate;
        let dx = 1.0 / f64::from(rate);
        if self.count == 0 {
            return Ok(());
        }
        if frames.is_empty() {
            frames
                .try_reserve_exact(self.count.min(audio.end / rate as usize * 100))
                .map_err(|_| InvalidArgument("insufficient memory for Burg frames"))?;
        }
        let width = (WINDOW / dx).round() as usize;

        let duration = len as f64 * dx;
        let steps = self.count - 1;
        let first_sample = if sample_rate == rate {
            dx * 0.5
        } else {
            0.5 * (self.total as f64 / f64::from(sample_rate) - (len - 1) as f64 / f64::from(rate))
        };
        let first = frame_time(
            first_sample - dx * 0.5 + 0.5 * duration,
            -0.5 * steps as f64,
        );
        let emphasis = libm::exp(-TAU * 50.0 * dx);
        // Gaussian window that decays to exp(-12) at its edges.
        let sigma = width as f64 / libm::sqrt(96.0);
        let window: Vec<_> = (0..width)
            .map(|i| {
                let t = i as f64 - 0.5 * (width - 1) as f64;
                let z = t / sigma;
                libm::exp(-0.5 * z * z)
            })
            .collect();
        let mut forward = vec![0.0; width];
        let mut backward = vec![0.0; width];

        for i in self.emitted..(audio.end / rate as usize * 100).min(self.count) {
            let mut row = [0.0; 11];
            row[0] = frame_time(first, i as f64);
            let center = ((row[0] - first_sample) / dx) as usize + 1;
            let start = center.saturating_sub(width / 2).min(len - width);
            let x = audio.window(start.saturating_sub(1)..start + width);
            if !x.iter().all(|&v| v == x[0]) {
                let mut prev = if start == 0 { 0.0 } else { x[0] };
                for ((f, &v), w) in forward.iter_mut().zip(&x[x.len() - width..]).zip(&window) {
                    *f = (v - emphasis * prev) * w;
                    prev = v;
                }
                if let Some(poly) = burg(&mut forward, &mut backward, self.order) {
                    poles(&mut row, &poly[..=self.order], rate)?;
                }
            }
            frames.push(row);
            self.emitted += 1;
        }
        Ok(())
    }
}

// Splitting the 10 ms hop keeps its product with a frame index exact. Compensate
// the addition too: a one-ulp error at a half-sample boundary changes the window.
fn frame_time(origin: f64, steps: f64) -> f64 {
    const SCALED: f64 = 134_217_729.0 * HOP;
    const HIGH: f64 = SCALED - (SCALED - HOP);
    let span = HIGH * steps;
    let sum = origin + span;
    let used = sum - origin;
    let error = (origin - (sum - used)) + (span - used);
    sum + (error + (HOP - HIGH) * steps)
}

fn burg(f: &mut [f64], b: &mut [f64], order: usize) -> Option<[f64; 11]> {
    b.copy_from_slice(f);
    let mut a = [0.0; 11];
    a[0] = 1.0;
    for m in 1..=order {
        // At lag m, pair forward errors ending at i with backward errors starting at i-m.
        let mut cross = 0.0;
        let mut energy = 0.0;
        for (&x, &y) in f[m..].iter().zip(b.iter()) {
            cross += x * y;
            energy += x * x + y * y;
        }
        if energy <= 0.0 || !energy.is_finite() {
            return None;
        }
        let reflection = -2.0 * cross / energy;
        if !reflection.is_finite() || reflection.abs() >= 1.0 {
            return None;
        }
        let old = a;
        for j in 1..=m {
            a[j] += reflection * old[m - j];
        }
        for (x, y) in f[m..].iter_mut().zip(b.iter_mut()) {
            (*x, *y) = (*x + reflection * *y, *y + reflection * *x);
        }
    }
    Some(a)
}

fn poles(row: &mut Frame, polynomial: &[f64], rate: u32) -> Result<(), InvalidArgument> {
    let mut pairs = Vec::with_capacity(5);
    for root in roots(polynomial)? {
        if root.im <= 0.0 {
            continue;
        }
        let hz = libm::atan2(root.im, root.re) * f64::from(rate) / TAU;
        let bw = pole_bandwidth_hz(root, rate).abs();
        if (50.0..=f64::from(rate) / 2.0 - 50.0).contains(&hz) && bw.is_finite() {
            pairs.push((hz, bw));
        }
    }
    pairs.sort_by(|a, b| a.0.total_cmp(&b.0));
    for (i, (hz, bw)) in pairs.into_iter().enumerate() {
        row[i + 1] = hz;
        row[i + 6] = bw;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn burg_minimizes_forward_and_backward_error() {
        let mut x = [1.0, 2.0, 3.0, 2.0, 1.0];
        let a = burg(&mut x, &mut [0.0; 5], 1).unwrap();
        assert!((a[1] + 8.0 / 9.0).abs() < 1e-14);
    }

    #[test]
    fn real_roots_are_skipped_and_conjugate_pair_keeps_its_bandwidth() {
        let mut row = [0.0; 11];
        poles(&mut row, &[1.0, -0.5, 0.25, -0.125], 10000).unwrap();
        assert!((row[1] - 2500.0).abs() < 1e-8);
        assert!((row[6] - 2206.356001526516).abs() < 1e-8);
        assert_eq!(row[2], 0.0);
    }

    #[test]
    fn overlapping_blocks_keep_one_frame_grid_and_pre_emphasis_history() {
        let x: Vec<_> = (0..32000).map(|i| libm::sin((i as f64) * 0.1)).collect();
        let mut plan = Plan::new(x.len(), 10000, 5000, 5).unwrap();
        plan.audio.seconds = 1;
        let mut frames = Vec::new();
        while let Some(range) = plan.input() {
            plan.append(&x[range], &mut frames).unwrap();
        }
        assert_eq!(frames, track(&x, 10000, 5000, 5).unwrap());
    }

    #[test]
    fn short_constant_and_impulsive_audio_stays_finite() {
        assert!(track(&[0.0; 20], 16000, 5500, 5).unwrap().is_empty());
        for level in [0.0, 0.5] {
            let mut x = vec![level; 1600];
            let flat = track(&x, 16000, 5000, 5).unwrap();
            assert!(flat.iter().all(|r| r[1..].iter().all(|&v| v == 0.0)));
            x[800] = 1.0;
            let frames = track(&x, 16000, 5000, 5).unwrap();
            assert!(frames.iter().flatten().all(|v| v.is_finite()));
        }
    }
}
