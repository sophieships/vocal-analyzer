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
        let resampler = (target_rate_hz != source_rate_hz).then(|| {
            // Force an odd length for a symmetric (linear-phase) filter.
            let num_taps = num_taps | 1;
            let cutoff_norm =
                PASSBAND_FRACTION * f64::from(target_rate_hz) / f64::from(source_rate_hz);
            Resampler {
                step: f64::from(source_rate_hz) / f64::from(target_rate_hz),
                taps: design_lowpass(num_taps, cutoff_norm),
                fir_tail: vec![0.0; num_taps - 1],
                carry: Vec::new(),
                pos: 0.0,
            }
        });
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
        let filtered = self.filter(samples);

        // Linear-interpolation resample with a carried fractional read head. For integer
        // ratios (48 kHz to 16 kHz, step 3) every fraction is zero.
        let mut stream = std::mem::take(&mut self.carry);
        stream.extend_from_slice(&filtered);
        let limit = stream.len() - 1;
        // Read-head positions pos, pos + step, (pos + step) + step, ...: each is the
        // previous one plus one step, as NumPy's add.accumulate computes them. The first
        // position whose integer part reaches `limit` is carried to the next chunk.
        let position_count = ((limit as f64 - self.pos) / self.step).ceil() as usize + 2;
        let mut positions = Vec::with_capacity(position_count);
        let mut position = self.pos;
        positions.push(position);
        for _ in 1..position_count {
            position += self.step;
            positions.push(position);
        }
        let count = positions
            .iter()
            .position(|position| position.floor() >= limit as f64)
            .unwrap_or(position_count);
        let outputs = positions[..count]
            .iter()
            .map(|&position| {
                let index = position as usize;
                let fraction = position - index as f64;
                (stream[index] * (1.0 - fraction) + stream[index + 1] * fraction) as f32
            })
            .collect();
        let next = positions[count];
        let keep = (next as usize).min(stream.len());
        self.carry = stream.split_off(keep);
        self.pos = next - keep as f64;
        outputs
    }

    /// The anti-alias FIR over the carried tail plus `samples`: NumPy's `valid`
    /// convolution, one output per input sample.
    fn filter(&mut self, samples: &[f64]) -> Vec<f64> {
        let taps = &self.taps;
        let mut buffered = std::mem::take(&mut self.fir_tail);
        buffered.extend_from_slice(samples);
        let filtered = buffered
            .windows(taps.len())
            .map(|window| {
                let mut total = 0.0;
                for (sample, tap) in window.iter().zip(taps.iter().rev()) {
                    total += sample * tap;
                }
                total
            })
            .collect();
        self.fir_tail = buffered.split_off(buffered.len() - (taps.len() - 1));
        filtered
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
