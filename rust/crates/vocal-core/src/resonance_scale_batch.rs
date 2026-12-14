//! Saved harmonic-envelope scale and 95% block bootstrap interval.
use crate::InvalidArgument;
use crate::memo::{Caches, with_caches};
use crate::numeric::percentile;
use crate::resampling::SavedSignal;
use crate::resonance_scale::{
    FrameCosts, HOP_S, HarmonicFrame, MAX_HARMONICS, MAX_SHIFT, MIN_HARMONICS, NUM_SHIFTS,
    SAMPLE_RATE_HZ, TEMPLATE_COUNT, argmin, curve_shape, decode_packaged_templates, estimate_shift,
    extract_harmonic_frame, extract_with_weights, frame_costs, harmonic_window, scale_of,
    single_frame_costs,
};
use crate::rounding::python_round;

const MAX_FRAMES: usize = 6000;
const BLOCK: usize = 50;
type Curve = [f64; NUM_SHIFTS];

#[derive(Debug, PartialEq)]
pub enum Estimate {
    Withheld(&'static str),
    Measured([(&'static str, f64); 6]),
}

/// The supplied track must use a 10 ms hop, including unvoiced frames.
///
/// # Errors
/// Rejects an invalid pitch track, audio block, or template fit.
pub fn measure(
    samples: &[f64],
    sample_rate: u32,
    times: &[f64],
    f0: &[f64],
) -> Result<Estimate, InvalidArgument> {
    let mut plan = Plan::new(samples.len(), sample_rate, times, f0)?;
    while let Some(range) = plan.input() {
        plan.append(
            samples
                .get(range)
                .ok_or(InvalidArgument("invalid PCM range"))?,
        )?;
    }
    plan.finish()
}

/// Benchmark the saved fit, prominence weighting and a 3.8 kHz cutoff on the
/// same selected frames. A low-band fit needs six harmonics on those frames.
///
/// # Errors
/// Returns the errors of [`measure`] or a mismatch between frames and their weights.
pub fn measure_variants(
    samples: &[f64],
    sample_rate: u32,
    times: &[f64],
    f0: &[f64],
) -> Result<[Estimate; 3], InvalidArgument> {
    let mut plan = Plan::new(samples.len(), sample_rate, times, f0)?;
    let mut weights = Vec::with_capacity(plan.selected.len());
    while let Some(range) = plan.input() {
        plan.append_using(
            samples
                .get(range)
                .ok_or(InvalidArgument("invalid PCM range"))?,
            |x, rate, half, hz| {
                let mut w = [0.0; MAX_HARMONICS];
                let frame = extract_with_weights(x, rate, half, hz, Some(&mut w))?;
                weights.push(w);
                Some(frame)
            },
        )?;
    }
    let baseline = plan.finish()?;
    let prominence = plan.finish_using(|i, frame, templates| {
        let w = weights
            .get(i)
            .ok_or(InvalidArgument("missing frame weights"))?;
        frame_costs(frame, templates, Some(w))
    })?;
    for frame in &mut plan.frames {
        let last = (3800.0 / frame.f0_hz) as usize;
        frame.count = frame.count.min(last.saturating_sub(frame.first_harmonic));
        if frame.count < MIN_HARMONICS {
            return Ok([
                baseline,
                prominence,
                Estimate::Withheld("too_few_low_band_harmonics"),
            ]);
        }
    }
    Ok([baseline, prominence, plan.finish()?])
}

#[derive(Debug)]
pub struct Plan {
    audio: SavedSignal,
    selected: Vec<(usize, usize, f64)>,
    frames: Vec<HarmonicFrame>,
    usable: usize,
    below_rate: bool,
}

impl Plan {
    /// # Errors
    /// Rejects unsupported rates or lengths, mismatched pitch tracks, irregular timing or allocation failure.
    pub fn new(
        total: usize,
        sample_rate: u32,
        times: &[f64],
        f0: &[f64],
    ) -> Result<Self, InvalidArgument> {
        if !(1..=192000).contains(&sample_rate) {
            return Err(InvalidArgument("invalid sample rate"));
        }
        if times.len() != f0.len()
            || times.first().is_some_and(|t| !t.is_finite())
            || !times
                .array_windows::<2>()
                .all(|[a, b]| (b - a - HOP_S).abs() <= 1.1e-7)
        {
            return Err(InvalidArgument(
                "expected matching pitch arrays at 10 ms intervals",
            ));
        }
        let audio = SavedSignal::new(total, sample_rate, SAMPLE_RATE_HZ.min(sample_rate))?;
        let rate = f64::from(SAMPLE_RATE_HZ);
        let windows = times.iter().zip(f0).filter_map(|(&t, &hz)| {
            let center = (t * rate).round_ties_even() as usize;
            let (half, _, _) = harmonic_window(audio.len, rate, center, hz)?;
            Some((center, half, hz))
        });
        let usable = windows.clone().count();
        let n = usable.min(MAX_FRAMES);
        let below_rate = sample_rate < SAMPLE_RATE_HZ;
        let mut selected = Vec::new();
        if n >= 300 && !below_rate {
            let stride = (usable - 1) as f64 / (n - 1) as f64;
            for (i, frame) in windows.enumerate() {
                if i == (selected.len() as f64 * stride).round_ties_even() as usize {
                    selected.push(frame);
                }
            }
        }
        let mut frames = Vec::new();
        frames
            .try_reserve_exact(selected.len())
            .map_err(|_| InvalidArgument("insufficient memory for harmonic frames"))?;
        Ok(Self {
            audio,
            selected,
            frames,
            usable,
            below_rate,
        })
    }

    pub fn input(&self) -> Option<core::ops::Range<usize>> {
        self.audio.input()
    }

    /// # Errors
    /// Rejects an incomplete or nonfinite block or a selected window that cannot be analyzed.
    pub fn append(&mut self, pcm: &[f64]) -> Result<(), InvalidArgument> {
        self.append_using(pcm, extract_harmonic_frame)
    }

    fn append_using(
        &mut self,
        pcm: &[f64],
        mut extract: impl FnMut(&[f64], f64, usize, f64) -> Option<HarmonicFrame>,
    ) -> Result<(), InvalidArgument> {
        let block_len = self.audio.seconds * SAMPLE_RATE_HZ as usize;
        let mut audio = self.audio.take(pcm)?;
        with_caches(&mut Caches::default(), || {
            // Selection checked both ends at 16 kHz. The one-second block overlap
            // covers the 25 ms half-window plus the resampling filter.
            for &(center, half, hz) in self.selected.iter().skip(self.frames.len()) {
                if center >= audio.end {
                    break;
                }
                if center < audio.end - block_len {
                    return Err(InvalidArgument("selected window missed its audio block"));
                }
                let x = audio.window(center - half..center + half)?;
                let frame = extract(x, f64::from(SAMPLE_RATE_HZ), half, hz)
                    .ok_or(InvalidArgument("unusable selected harmonic window"))?;
                self.frames.push(frame);
            }
            Ok(())
        })
    }

    /// # Errors
    /// Requires every selected frame and a valid template fit and bootstrap interval.
    pub fn finish(&self) -> Result<Estimate, InvalidArgument> {
        self.finish_using(|_, frame, templates| single_frame_costs(frame, templates))
    }

    fn finish_using(
        &self,
        costs: impl Fn(usize, &HarmonicFrame, &[f32]) -> Result<FrameCosts, InvalidArgument>,
    ) -> Result<Estimate, InvalidArgument> {
        if self.input().is_some() || self.frames.len() != self.selected.len() {
            return Err(InvalidArgument("incomplete PCM"));
        }
        if self.below_rate {
            return Ok(Estimate::Withheld("sample_rate_below_16khz"));
        }
        let n = self.frames.len();
        if n < 300 {
            return Ok(Estimate::Withheld("too_few_voiced_frames"));
        }
        let templates = decode_packaged_templates()?;
        let mut total = [0.0; NUM_SHIFTS];
        let mut counts = [[0usize; TEMPLATE_COUNT]; NUM_SHIFTS];
        let mut blocks = Vec::with_capacity(n.div_ceil(BLOCK));
        for (block_index, chunk) in self.frames.chunks(BLOCK).enumerate() {
            let mut block = [0.0; NUM_SHIFTS];
            for (offset, frame) in chunk.iter().enumerate() {
                let (cost, best) = costs(block_index * BLOCK + offset, frame, &templates)?;
                let sums = total.iter_mut().zip(&mut block).zip(&mut counts);
                for (((sum, partial), row), (value, winner)) in sums.zip(cost.into_iter().zip(best))
                {
                    *sum += value;
                    *partial += value;
                    *row.get_mut(usize::from(winner))
                        .ok_or(InvalidArgument("invalid template index"))? += 1;
                }
            }
            blocks.push(block);
        }
        let best = argmin(&total);
        if best == 0 || best + 1 == NUM_SHIFTS {
            return Ok(Estimate::Withheld("scale_out_of_range"));
        }
        let shift = estimate_shift(&total);
        let column = (shift.round_ties_even() as i32 + MAX_SHIFT) as usize;
        let Some((usage, cost)) = counts.get(column).zip(total.get(column)) else {
            return Err(InvalidArgument("invalid scale column"));
        };
        let entropy = usage
            .iter()
            .filter(|&&k| k > 0)
            .map(|&k| {
                let p = k as f64 / n as f64;
                -p * libm::log(p)
            })
            .sum();
        let variety = python_round(libm::exp(entropy), 2);
        if variety < 6.5 {
            return Ok(Estimate::Withheld("too_little_sound_variety"));
        }
        let shape = curve_shape(&total).ok_or(InvalidArgument("empty scale curve"))?;
        if shape.margin < 0.3 {
            return Ok(Estimate::Withheld("competing_scale_minimum"));
        }
        let [low, high] = shift_interval(&blocks)?;
        Ok(Estimate::Measured([
            ("scale", python_round(scale_of(shift), 4)),
            ("interval_low", python_round(scale_of(low), 4)),
            ("interval_high", python_round(scale_of(high), 4)),
            ("voiced_s", python_round(self.usable as f64 * HOP_S, 2)),
            ("fit_rms_db", python_round(libm::sqrt(cost / n as f64), 2)),
            ("template_variety", variety),
        ]))
    }
}

// PCG XSL RR 128/64 with the initial state and stream of NumPy default_rng(0).
// Bounded integer draws consume the low 32 bits first and use Lemire rejection.
fn block_indices(n: u32) -> impl Iterator<Item = usize> {
    let mut state = 35399562948360463058890781895381311971u128;
    std::iter::from_fn(move || {
        state = state
            .wrapping_mul(47026247687942121848144207491837523525)
            .wrapping_add(87136372517582989555478159403783844777);
        let bits = ((state ^ (state >> 64)) as u64).rotate_right((state >> 122) as u32);
        Some([bits as u32, (bits >> 32) as u32])
    })
    .flatten()
    .filter_map(move |r| {
        let product = u64::from(r) * u64::from(n);
        (product as u32 >= n.wrapping_neg() % n).then_some((product >> 32) as usize)
    })
}

fn shift_interval(blocks: &[Curve]) -> Result<[f64; 2], InvalidArgument> {
    let mut draws = block_indices(blocks.len() as u32);
    let mut shifts = [0.0; 200];
    for shift in &mut shifts {
        let mut curve = [0.0; NUM_SHIFTS];
        for index in draws.by_ref().take(blocks.len()) {
            let block = blocks
                .get(index)
                .ok_or(InvalidArgument("invalid bootstrap draw"))?;
            for (sum, value) in curve.iter_mut().zip(block) {
                *sum += value;
            }
        }
        *shift = estimate_shift(&curve);
    }
    percentile(&shifts, &[2.5, 97.5])?
        .try_into()
        .map_err(|_| InvalidArgument("invalid bootstrap interval"))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_failed_extraction_cannot_finish_as_a_shorter_recording() {
        let times: Vec<_> = (1..=400).map(|i| i as f64 * 0.01).collect();
        let mut plan = Plan::new(64_000, 16_000, &times, &[160.0; 400]).unwrap();
        let samples = vec![0.0; 64_000];
        let failed = plan.append_using(&samples, |_, _, _, _| None);
        assert_eq!(failed.unwrap_err().0, "unusable selected harmonic window");
        assert_eq!(plan.finish().unwrap_err().0, "incomplete PCM");
    }

    #[test]
    fn bootstrap_draws_follow_seeded_numpy_stream() {
        assert_eq!(
            block_indices(7).take(15).collect::<Vec<_>>(),
            [5, 4, 3, 1, 2, 0, 0, 0, 1, 5, 4, 6, 3, 4, 6]
        );
    }
}
