//! Saved formants from the Burg forward/backward prediction error recursion
//! (Burg, 1975; Childers, 1978). The Gaussian's 25 ms effective width uses 50 ms of PCM.

use crate::InvalidArgument;
use crate::formant_peaks::{pole_bandwidth_hz, reflect_coefficients};
use crate::resampling::SavedSignal;
use crate::roots::roots;
use core::f64::consts::TAU;

const HOP: f64 = 0.01;
const WINDOW: f64 = 0.05;

/// Rows are time in seconds, F1–F5 and their bandwidths in Hz. A missing pair is zero.
pub type Frame = [f64; 11];

/// Estimate formants for an entire recording.
///
/// # Errors
/// Propagates configuration errors from [`Plan::new`] and analysis errors from [`Plan::append`].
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
    /// # Errors
    /// Requires a sample rate of 8–192 kHz, a ceiling of 1–16 kHz, one to five formants
    /// and a recording length representable on the resampled grid.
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
        let audio = SavedSignal::new(total, sample_rate, rate)?;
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

    /// # Errors
    /// Requires the next complete block of finite PCM from [`Self::input`]. Returns an
    /// error if frame storage cannot be reserved or the LPC root solver fails.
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
        let end = self.count.min(audio.end / rate as usize * 100);
        frames
            .try_reserve(end - self.emitted)
            .map_err(|_| InvalidArgument("insufficient memory for Burg frames"))?;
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

        for i in self.emitted..end {
            let mut row = [0.0; 11];
            row[0] = frame_time(first, i as f64);
            let center = ((row[0] - first_sample) / dx) as usize + 1;
            let start = center.saturating_sub(width / 2).min(len - width);
            let x = audio.window(start.saturating_sub(1)..start + width)?;
            let (&head, tail) = x
                .split_first()
                .ok_or(InvalidArgument("empty Burg window"))?;
            let (mut prev, frame) = if start == 0 { (0.0, x) } else { (head, tail) };
            if frame.len() != width {
                return Err(InvalidArgument("incomplete Burg window"));
            }
            if !tail.iter().all(|&v| v == head) {
                for ((f, &v), w) in forward.iter_mut().zip(frame).zip(&window) {
                    *f = (v - emphasis * prev) * w;
                    prev = v;
                }
                if let Some(poly) = burg(&mut forward, &mut backward, self.order) {
                    // Plan::new limits the polynomial to five pole pairs.
                    let (coeffs, _) = poly.split_at(self.order + 1);
                    poles(&mut row, coeffs, rate)?;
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
        let (_, forward) = f.split_at_mut(m);
        let (backward, _) = b.split_at_mut(forward.len());
        for (&x, &y) in forward.iter().zip(backward.iter()) {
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
        let (next, inner) = a.get_mut(1..=m)?.split_last_mut()?;
        reflect_coefficients(inner, reflection);
        *next += reflection;
        for (x, y) in forward.iter_mut().zip(backward) {
            (*x, *y) = (*x + reflection * *y, *y + reflection * *x);
        }
    }
    Some(a)
}

fn poles(row: &mut Frame, polynomial: &[f64], rate: u32) -> Result<(), InvalidArgument> {
    let mut pairs = [(0.0, 0.0); 5];
    let mut count = 0;
    for root in roots(polynomial)? {
        if root.im <= 0.0 {
            continue;
        }
        let hz = libm::atan2(root.im, root.re) * f64::from(rate) / TAU;
        let bw = pole_bandwidth_hz(root, rate).abs();
        if (50.0..=f64::from(rate) / 2.0 - 50.0).contains(&hz) && bw.is_finite() {
            let slot = pairs
                .get_mut(count)
                .ok_or(InvalidArgument("too many Burg pole pairs"))?;
            *slot = (hz, bw);
            count += 1;
        }
    }
    let (found, _) = pairs.split_at_mut(count);
    found.sort_by(|a, b| a.0.total_cmp(&b.0));
    let (_, columns) = row.split_at_mut(1);
    let (frequencies, bandwidths) = columns.split_at_mut(5);
    for ((frequency, bandwidth), &(hz, bw)) in
        frequencies.iter_mut().zip(bandwidths).zip(found.iter())
    {
        *frequency = hz;
        *bandwidth = bw;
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
    fn rejects_unrepresentable_resampled_length_before_requesting_pcm() {
        assert!(Plan::new(usize::MAX, 8000, 16000, 5).is_err());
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
