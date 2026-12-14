//! Centered, rational-rate Kaiser FIR. Every output position is relative to the
//! recording midpoint, so splitting the input cannot change its fractional phase.
use crate::InvalidArgument;
use crate::numeric::sinc;
use std::ops::Range;

const INVALID_WINDOW: InvalidArgument = InvalidArgument("resampling window outside audio block");
const FFT_PADDING: usize = 4096;
const BETA: f64 = 11.5;
const CROSSINGS: f64 = 256.0;

fn i0(x: f64) -> f64 {
    let (mut sum, mut term) = (1.0, 1.0);
    let mut k = 1.0;
    loop {
        let a = x / (2.0 * k);
        term *= a * a;
        if term <= sum * f64::EPSILON {
            return sum;
        }
        sum += term;
        k += 1.0;
    }
}

pub(crate) fn kaiser_sinc(cutoff: f64, phase: f64, crossings: f64) -> Vec<f64> {
    let radius = (crossings / cutoff).ceil() as i32;
    let mut taps: Vec<_> = (1 - radius..=radius)
        .map(|i| {
            let x = (f64::from(i) - phase) * cutoff;
            let u = x / crossings;
            if u.abs() > 1.0 {
                return 0.0;
            }
            sinc(x) * i0(BETA * libm::sqrt(1.0 - u * u))
        })
        .collect();
    // Unit gain for each phase cancels the common cutoff / I0(beta) factor.
    let gain: f64 = taps.iter().sum();
    for tap in &mut taps {
        *tap /= gain;
    }
    taps
}

#[derive(Debug)]
pub(crate) struct SavedSignal {
    total: usize,
    source: usize,
    target: usize,
    pub len: usize,
    next: usize,
    pub seconds: usize,
}

impl SavedSignal {
    pub fn new(total: usize, source: u32, target: u32) -> Result<Self, InvalidArgument> {
        let len = (total as f64 * f64::from(target) / f64::from(source)).round() as usize;
        // Midpoint coordinates use twice the sample index in units of the other rate.
        if 2 * total as u128 * u128::from(target) + u128::from(source) > i64::MAX as u128
            || 2 * len as u128 * u128::from(source) > i64::MAX as u128
            || len == usize::MAX
        {
            return Err(InvalidArgument("recording too long to resample"));
        }
        Ok(Self {
            total,
            source: source as usize,
            target: target as usize,
            len,
            next: 0,
            seconds: 8,
        })
    }

    pub fn plan_downsampling(&mut self) {
        // Keep the full spectrum when it fits. For longer takes, budget smaller
        // transforms to leave room for the growing output and one-second overlaps.
        self.seconds = if self.total <= (1 << 22) - FFT_PADDING {
            self.total.div_ceil(self.source)
        } else {
            (2_000_000 / self.source).saturating_sub(2).clamp(1, 32)
        };
    }

    // A second of overlap covers the longest window, pre-emphasis and FIR support.
    pub fn input(&self) -> Option<Range<usize>> {
        let start = self.next.checked_mul(self.source)?;
        let end = start.saturating_add((self.seconds + 1).saturating_mul(self.source));
        (start < self.total).then(|| start.saturating_sub(self.source)..end.min(self.total))
    }

    pub fn take<'a>(&mut self, pcm: &'a [f64]) -> Result<Block<'a>, InvalidArgument> {
        let range = self.input().ok_or(InvalidArgument("no remaining PCM"))?;
        if pcm.len() != range.len() || !pcm.iter().all(|x| x.is_finite()) {
            return Err(InvalidArgument("expected a complete block of finite PCM"));
        }
        let next = self.next.checked_add(self.seconds).ok_or(INVALID_WINDOW)?;
        let end = next.checked_mul(self.target).ok_or(INVALID_WINDOW)?;
        self.next = next;
        Ok(Block {
            pcm,
            end,
            source: self.source as i64,
            target: self.target as i64,
            origin: (self.total as i64 - 1 - 2 * range.start as i64) * self.target as i64
                - (self.len as i64 - 1) * self.source as i64,
            phases: vec![Vec::new(); self.target],
            buffer: Vec::new(),
            first: 0,
        })
    }
}

pub(crate) struct Block<'a> {
    pcm: &'a [f64],
    pub end: usize,
    source: i64,
    target: i64,
    origin: i64,
    phases: Vec<Vec<f64>>,
    buffer: Vec<f64>,
    first: usize,
}

impl Block<'_> {
    // Limit the anti-alias transition to the last frequency bin. Broader
    // transitions change voicing in quiet passages with energy near 8 kHz.
    pub fn downsample(
        self,
        output: &mut Vec<f64>,
        signal: &SavedSignal,
    ) -> Result<(), InvalidArgument> {
        use crate::fft::{irfft, rfft};
        let n = (self.pcm.len() + FFT_PADDING).next_power_of_two();
        let whole = signal
            .total
            .checked_add(FFT_PADDING)
            .and_then(usize::checked_next_power_of_two)
            .ok_or(InvalidArgument("recording too long for FFT"))?;
        let edge = whole as f64 * self.target as f64 / (2. * self.source as f64);
        let mut spectrum = rfft(self.pcm, n)?;
        // A real-only last bin contributes half the bandwidth of a conjugate pair.
        // Project the whole recording's passband onto each block, including the
        // half bin at DC, so a shorter final block has the same cutoff.
        let real_only = edge.fract() < 0.5;
        if n == whole {
            let count = edge as usize;
            spectrum.truncate(count);
            if real_only {
                spectrum.last_mut().ok_or(INVALID_WINDOW)?.im = 0.;
            }
        } else {
            let width = edge.floor() - if real_only { 1. } else { 0.5 };
            let bins = width * n as f64 / whole as f64 + 0.5;
            let index = bins as usize;
            spectrum.truncate(index + 1);
            let last = spectrum.get_mut(index).ok_or(INVALID_WINDOW)?;
            last.re *= bins.fract();
            last.im *= bins.fract();
        }
        let filtered = irfft(&spectrum, n)?;
        let mut block = Block {
            pcm: filtered.get(..self.pcm.len()).ok_or(INVALID_WINDOW)?,
            ..self
        };
        output.extend_from_slice(block.interpolate(
            output.len()..block.end.min(signal.len),
            1.,
            48.,
        )?);
        Ok(())
    }

    pub fn window(&mut self, range: Range<usize>) -> Result<&[f64], InvalidArgument> {
        self.interpolate(
            range,
            (self.target as f64 / self.source as f64).min(1.),
            CROSSINGS,
        )
    }

    fn interpolate(
        &mut self,
        range: Range<usize>,
        cutoff: f64,
        crossings: f64,
    ) -> Result<&[f64], InvalidArgument> {
        if self.source == self.target {
            let offset = (-self.origin / (2 * self.target)) as usize;
            let start = range.start.checked_sub(offset).ok_or(INVALID_WINDOW)?;
            let end = range.end.checked_sub(offset).ok_or(INVALID_WINDOW)?;
            return self.pcm.get(start..end).ok_or(INVALID_WINDOW);
        }
        // Pitch-dependent windows may shrink or start earlier than the previous one.
        let skip = range.start.wrapping_sub(self.first).min(self.buffer.len());
        self.buffer.drain(..skip);
        self.buffer.truncate(range.len());
        self.first = range.start;
        for i in range.start + self.buffer.len()..range.end {
            let pos = self.origin + 2 * i as i64 * self.source;
            let base = pos.div_euclid(2 * self.target);
            let phase = pos.rem_euclid(2 * self.target);
            let taps = self
                .phases
                .get_mut(phase as usize / 2)
                .ok_or(INVALID_WINDOW)?;
            if taps.is_empty() {
                *taps = kaiser_sinc(cutoff, phase as f64 / (2 * self.target) as f64, crossings);
            }
            let start = base + 1 - taps.len() as i64 / 2;
            let &center = self.pcm.get(base.max(0) as usize).ok_or(INVALID_WINDOW)?;
            let mut value = 0.0;
            if let Ok(start) = usize::try_from(start)
                && let Some(samples) = self.pcm.get(start..start + taps.len())
            {
                for (&sample, &tap) in samples.iter().zip(taps.iter()) {
                    value += (sample - center) * tap;
                }
            } else {
                for (j, &tap) in taps.iter().enumerate() {
                    let index = (start + j as i64).clamp(0, self.pcm.len() as i64 - 1);
                    value += (self.pcm.get(index as usize).ok_or(INVALID_WINDOW)? - center) * tap;
                }
            }
            self.buffer.push(center + value);
        }
        Ok(&self.buffer)
    }
}

#[test]
fn fir_preserves_dc_and_rejects_stopband_tones() {
    use std::f64::consts::TAU;
    let tone = |i| libm::sin(TAU * 5600.0 * i as f64 / 48000.0);
    let samples: Vec<_> = (0..4800).map(|i| 1.0 + tone(i)).collect();
    let mut signal = SavedSignal::new(samples.len(), 48000, 11000).unwrap();
    let mut block = signal.take(&samples).unwrap();
    let interior = block.window(300..800).unwrap();
    assert!(interior.iter().all(|v| (v - 1.0).abs() < 1e-5));
}
