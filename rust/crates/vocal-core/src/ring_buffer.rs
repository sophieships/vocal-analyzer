//! Bounded mono sample buffering and fixed-hop frame scheduling.
//!
//! The buffer stores float32. Every sample count derived from a duration rounds half to
//! even, as Python's `round()` does (`rounding::round_to_int`), because the configuration
//! comes from Python's `RealtimeConfig`. Absolute sample counters are `u64`, so a session
//! outlasts a 32-bit `usize` on wasm32.

use crate::InvalidArgument;
use crate::rounding::round_to_int;

fn check_timestamp(timestamp_s: f64, last: Option<f64>) -> Result<(), InvalidArgument> {
    if !timestamp_s.is_finite() || timestamp_s < 0.0 {
        return Err(InvalidArgument(
            "timestamp_s must be finite and non-negative",
        ));
    }
    if last.is_some_and(|last| timestamp_s < last) {
        return Err(InvalidArgument("timestamp_s must be monotonic"));
    }
    Ok(())
}

/// Fixed-size chronological ring buffer for mono float samples.
#[derive(Debug, Clone)]
pub struct MonoRingBuffer {
    sample_rate_hz: u32,
    buffer: Vec<f32>,
    write_pos: usize,
    size: usize,
    total_samples_written: u64,
    last_timestamp_s: Option<f64>,
}

impl MonoRingBuffer {
    pub fn new(sample_rate_hz: u32, max_duration_s: f64) -> Result<Self, InvalidArgument> {
        if sample_rate_hz == 0 {
            return Err(InvalidArgument("sample_rate_hz must be positive"));
        }
        if max_duration_s <= 0.0 {
            return Err(InvalidArgument("max_duration_s must be positive"));
        }
        let capacity = round_to_int(f64::from(sample_rate_hz) * max_duration_s)?.max(1);
        Ok(Self {
            sample_rate_hz,
            buffer: vec![0.0; capacity as usize],
            write_pos: 0,
            size: 0,
            total_samples_written: 0,
            last_timestamp_s: None,
        })
    }

    pub(crate) fn reset(&mut self) {
        self.write_pos = 0;
        self.size = 0;
        self.total_samples_written = 0;
        self.last_timestamp_s = None;
    }

    pub fn sample_rate_hz(&self) -> u32 {
        self.sample_rate_hz
    }

    pub fn capacity_samples(&self) -> usize {
        self.buffer.len()
    }

    pub fn size(&self) -> usize {
        self.size
    }

    pub fn total_samples_written(&self) -> u64 {
        self.total_samples_written
    }

    pub fn duration_s(&self) -> f64 {
        self.size as f64 / f64::from(self.sample_rate_hz)
    }

    /// The timestamp checks `append` runs before it reads any sample.
    pub fn check_timestamp(&self, timestamp_s: f64) -> Result<(), InvalidArgument> {
        check_timestamp(timestamp_s, self.last_timestamp_s)
    }

    /// Append mono samples at a monotonic source timestamp.
    pub fn append(&mut self, samples: &[f32], timestamp_s: f64) -> Result<(), InvalidArgument> {
        self.check_timestamp(timestamp_s)?;
        if !samples.iter().all(|sample| sample.is_finite()) {
            return Err(InvalidArgument("samples must be finite"));
        }
        self.last_timestamp_s = Some(timestamp_s);
        let capacity = self.buffer.len();
        if samples.len() >= capacity {
            self.buffer
                .copy_from_slice(&samples[samples.len() - capacity..]);
            self.write_pos = 0;
            self.size = capacity;
        } else if !samples.is_empty() {
            let first = samples.len().min(capacity - self.write_pos);
            self.buffer[self.write_pos..self.write_pos + first].copy_from_slice(&samples[..first]);
            let remaining = samples.len() - first;
            self.buffer[..remaining].copy_from_slice(&samples[first..]);
            self.write_pos = (self.write_pos + samples.len()) % capacity;
            self.size = capacity.min(self.size + samples.len());
        }
        self.total_samples_written += samples.len() as u64;
        Ok(())
    }

    /// Return up to the latest `duration_s` of samples in chronological order.
    pub fn latest(&self, duration_s: f64) -> Result<Vec<f32>, InvalidArgument> {
        if duration_s <= 0.0 {
            return Err(InvalidArgument("duration_s must be positive"));
        }
        let wanted = round_to_int(duration_s * f64::from(self.sample_rate_hz))?;
        Ok(self.latest_samples(usize::try_from(wanted).unwrap_or(0)))
    }

    /// Return up to `duration_s` of samples ending before the absolute `sample_index`.
    pub fn window_ending_at(
        &self,
        sample_index: u64,
        duration_s: f64,
    ) -> Result<Vec<f32>, InvalidArgument> {
        if duration_s <= 0.0 {
            return Err(InvalidArgument("duration_s must be positive"));
        }
        let sample_count = round_to_int(duration_s * f64::from(self.sample_rate_hz))?;
        if sample_count <= 0 || self.size == 0 {
            return Ok(Vec::new());
        }
        let earliest_index = self.total_samples_written - self.size as u64;
        let end_index = sample_index.min(self.total_samples_written);
        if end_index <= earliest_index {
            return Ok(Vec::new());
        }
        // available <= size, so it and count fit a usize.
        let available = (end_index - earliest_index) as usize;
        let count = available.min(usize::try_from(sample_count).unwrap_or(usize::MAX));
        let offset = available - count;
        Ok(self.chronological(self.earliest_pos() + offset, count))
    }

    /// Return stored samples in the half-open absolute range `[start_index, end_index)`.
    pub fn samples_range(&self, start_index: u64, end_index: u64) -> Vec<f32> {
        if self.size == 0 || end_index <= start_index {
            return Vec::new();
        }
        let earliest = self.total_samples_written - self.size as u64;
        let lo = start_index.max(earliest);
        let hi = end_index.min(self.total_samples_written);
        if hi <= lo {
            return Vec::new();
        }
        let offset = (lo - earliest) as usize;
        let count = (hi - lo) as usize;
        self.chronological(self.earliest_pos() + offset, count)
    }

    /// Return the latest `sample_count` samples (at most `size`) in chronological order.
    pub fn latest_samples(&self, sample_count: usize) -> Vec<f32> {
        let count = sample_count.min(self.size);
        let capacity = self.buffer.len();
        // write_pos - count, modulo the capacity.
        self.chronological(self.write_pos + capacity - count, count)
    }

    /// Ring position of the oldest stored sample: `(write_pos - size) % capacity`.
    fn earliest_pos(&self) -> usize {
        self.write_pos + self.buffer.len() - self.size
    }

    /// `count` samples starting at ring position `start` (taken modulo the capacity).
    fn chronological(&self, start: usize, count: usize) -> Vec<f32> {
        let capacity = self.buffer.len();
        let start = start % capacity;
        if start + count <= capacity {
            return self.buffer[start..start + count].to_vec();
        }
        let first = capacity - start;
        let mut samples = Vec::with_capacity(count);
        samples.extend_from_slice(&self.buffer[start..]);
        samples.extend_from_slice(&self.buffer[..count - first]);
        samples
    }
}

/// One scheduled analysis frame position.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct FramePosition {
    pub packet_index: u64,
    pub sample_index: u64,
    pub timestamp_s: f64,
}

/// Emit fixed-hop frame positions across arbitrary packet boundaries.
#[derive(Debug, Clone)]
pub struct FrameScheduler {
    sample_rate_hz: u32,
    hop_samples: u64,
    samples_seen: u64,
    next_frame_sample: u64,
    packet_index: u64,
    last_timestamp_s: Option<f64>,
}

impl FrameScheduler {
    pub fn new(sample_rate_hz: u32, hop_duration_s: f64) -> Result<Self, InvalidArgument> {
        if sample_rate_hz == 0 {
            return Err(InvalidArgument("sample_rate_hz must be positive"));
        }
        if hop_duration_s <= 0.0 {
            return Err(InvalidArgument("hop_duration_s must be positive"));
        }
        let hop_samples = round_to_int(f64::from(sample_rate_hz) * hop_duration_s)?.max(1);
        Ok(Self {
            sample_rate_hz,
            hop_samples: hop_samples as u64,
            samples_seen: 0,
            next_frame_sample: 0,
            packet_index: 0,
            last_timestamp_s: None,
        })
    }

    pub fn sample_rate_hz(&self) -> u32 {
        self.sample_rate_hz
    }

    pub(crate) fn reset(&mut self) {
        self.samples_seen = 0;
        self.next_frame_sample = 0;
        self.packet_index = 0;
        self.last_timestamp_s = None;
    }

    pub fn hop_samples(&self) -> u64 {
        self.hop_samples
    }

    pub fn samples_seen(&self) -> u64 {
        self.samples_seen
    }

    /// Advance by one chunk whose timestamp is the first sample's time.
    pub fn accept(
        &mut self,
        sample_count: u64,
        timestamp_s: f64,
    ) -> Result<Vec<FramePosition>, InvalidArgument> {
        check_timestamp(timestamp_s, self.last_timestamp_s)?;
        self.last_timestamp_s = Some(timestamp_s);
        let chunk_start = self.samples_seen;
        let chunk_end = chunk_start + sample_count;
        let mut frames = Vec::new();
        while self.next_frame_sample < chunk_end {
            // Both operands convert to f64 exactly, so the division rounds once.
            let offset = self.next_frame_sample - chunk_start;
            frames.push(FramePosition {
                packet_index: self.packet_index,
                sample_index: self.next_frame_sample,
                timestamp_s: timestamp_s + (offset as f64 / f64::from(self.sample_rate_hz)),
            });
            self.packet_index += 1;
            self.next_frame_sample += self.hop_samples;
        }
        self.samples_seen = chunk_end;
        Ok(frames)
    }
}
