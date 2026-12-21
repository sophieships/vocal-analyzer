//! Stateful streaming decimation for live formant analysis.
//!
//! The browser streams PCM at the
//! microphone's rate (typically 48 kHz, some devices 44.1 kHz); formant analysis runs at
//! 16 kHz. The decimator carries the FIR filter's input tail and the fractional read
//! position across calls, so decimating a stream chunk by chunk yields the same samples
//! as decimating it whole.

mod saved;
pub(crate) use saved::{SavedSignal, kaiser_sinc};

use crate::InvalidArgument;
use crate::numeric::{blackman, sinc, sum};

pub const RESONANCE_ANALYSIS_RATE_HZ: u32 = 16_000;
pub const DEFAULT_NUM_TAPS: usize = 201;

/// Passband edge as a fraction of the target Nyquist.
const PASSBAND_FRACTION: f64 = 0.85;

/// Anti-aliasing rational resampler with cross-chunk continuity.
///
/// A source at or below the target rate passes through unchanged (as float32), like the
/// offline engine, which never upsamples.
#[derive(Debug, Clone)]
pub struct StreamingDecimator {
    source_rate_hz: u32,
    target_rate_hz: u32,
    resampler: Option<Resampler>,
}

#[derive(Debug, Clone)]
struct Resampler {
    step: f64,
    taps: Vec<f64>,
    /// The trailing input samples the next chunk's filter needs.
    fir_tail: Vec<f64>,
    /// Filtered samples not yet consumed by the read head.
    carry: Vec<f64>,
    /// Fractional read position within `carry` followed by the next filtered chunk.
    pos: f64,
}

impl StreamingDecimator {
    /// # Errors
    /// Both rates must be positive. The filter needs at least three taps
    /// and must fit in an addressable array.
    pub fn new(
        source_rate_hz: u32,
        target_rate_hz: u32,
        num_taps: usize,
    ) -> Result<Self, InvalidArgument> {
        if source_rate_hz == 0 || target_rate_hz == 0 {
            return Err(InvalidArgument("sample rates must be positive"));
        }
        if num_taps < 3 {
            return Err(InvalidArgument("num_taps must be at least 3"));
        }
        let target_rate_hz = target_rate_hz.min(source_rate_hz);
        let resampler = if target_rate_hz == source_rate_hz {
            None
        } else {
            // Force an odd length for a symmetric (linear-phase) filter.
            let num_taps = num_taps | 1;
            std::alloc::Layout::array::<f64>(num_taps)
                .map_err(|_| InvalidArgument("num_taps exceeds addressable memory"))?;
            let cutoff_norm =
                PASSBAND_FRACTION * f64::from(target_rate_hz) / f64::from(source_rate_hz);
            Some(Resampler {
                step: f64::from(source_rate_hz) / f64::from(target_rate_hz),
                taps: design_lowpass(num_taps, cutoff_norm),
                fir_tail: vec![0.0; num_taps - 1],
                carry: Vec::new(),
                pos: 0.0,
            })
        };
        Ok(Self {
            source_rate_hz,
            target_rate_hz,
            resampler,
        })
    }

    pub fn source_rate_hz(&self) -> u32 {
        self.source_rate_hz
    }

    pub fn output_rate_hz(&self) -> u32 {
        self.target_rate_hz
    }

    pub fn is_identity(&self) -> bool {
        self.resampler.is_none()
    }

    pub(crate) fn reset(&mut self) {
        if let Some(resampler) = &mut self.resampler {
            resampler.fir_tail.fill(0.0);
            resampler.carry.clear();
            resampler.pos = 0.0;
        }
    }

    /// Decimate one input chunk, continuing seamlessly from the last call.
    pub fn process(&mut self, samples: &[f64]) -> Vec<f32> {
        match &mut self.resampler {
            None => samples.iter().map(|&sample| sample as f32).collect(),
            Some(resampler) => resampler.process(samples),
        }
    }
}

impl Resampler {
    fn process(&mut self, samples: &[f64]) -> Vec<f32> {
        if samples.is_empty() {
            return Vec::new();
        }
        let mut stream = std::mem::take(&mut self.carry);
        self.filter(samples, &mut stream);

        // Accumulate the step in order to match NumPy. Interpolation needs two
        // samples even at an integer position, so retain a lone left sample.
        let mut next = self.pos;
        let mut outputs = Vec::with_capacity((stream.len() as f64 / self.step).ceil() as usize);
        while let Some(&[left, right, ..]) = stream.get(next as usize..) {
            let fraction = next - (next as usize) as f64;
            outputs.push((left * (1.0 - fraction) + right * fraction) as f32);
            next += self.step;
        }
        let keep = (next as usize).min(stream.len());
        self.carry = stream.split_off(keep);
        self.pos = next - keep as f64;
        outputs
    }

    /// The anti-alias FIR over the carried tail plus `samples`: NumPy's `valid`
    /// convolution, one output per input sample.
    fn filter(&mut self, samples: &[f64], stream: &mut Vec<f64>) {
        let taps = &self.taps;
        let mut buffered = std::mem::take(&mut self.fir_tail);
        buffered.extend_from_slice(samples);
        stream.extend(buffered.windows(taps.len()).map(|window| {
            let mut total = 0.0;
            for (sample, tap) in window.iter().zip(taps.iter().rev()) {
                total += sample * tap;
            }
            total
        }));
        self.fir_tail = buffered.split_off(buffered.len() - (taps.len() - 1));
    }
}

/// A Blackman-windowed sinc low-pass normalized to unit DC gain; `cutoff_norm` is the
/// -6 dB cutoff as a fraction of the input Nyquist.
fn design_lowpass(num_taps: usize, cutoff_norm: f64) -> Vec<f64> {
    let center = (num_taps - 1) as f64 / 2.0;
    let window = blackman(num_taps);
    let taps: Vec<f64> = window
        .iter()
        .enumerate()
        .map(|(index, weight)| cutoff_norm * sinc(cutoff_norm * (index as f64 - center)) * weight)
        .collect();
    let total = sum(&taps);
    taps.iter().map(|tap| tap / total).collect()
}
