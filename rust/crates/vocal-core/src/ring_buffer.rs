//! Bounded mono sample buffering and fixed-hop frame scheduling.
//!
//! The buffer stores float32. Every sample count derived from a duration rounds half to
//! even, as Python's `round()` does (`rounding::round_to_int`), because the configuration
//! comes from Python's `RealtimeConfig`. Absolute sample counters are `u64`, so a session
//! outlasts a 32-bit `usize` on wasm32.

use std::collections::VecDeque;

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
    buffer: VecDeque<f32>,
    capacity: usize,
    total_samples_written: u64,
    last_timestamp_s: Option<f64>,
}

impl MonoRingBuffer {
    /// # Errors
    /// The rate and duration must be positive and the sample storage must fit one allocation.
    pub fn new(sample_rate_hz: u32, max_duration_s: f64) -> Result<Self, InvalidArgument> {
        if sample_rate_hz == 0 {
            return Err(InvalidArgument("sample_rate_hz must be positive"));
        }
        if max_duration_s <= 0.0 {
            return Err(InvalidArgument("max_duration_s must be positive"));
        }
        let capacity = round_to_int(f64::from(sample_rate_hz) * max_duration_s)?.max(1);
        let capacity = usize::try_from(capacity)
            .map_err(|_| InvalidArgument("ring buffer capacity is too large"))?;
        let mut buffer = VecDeque::new();
        buffer
            .try_reserve_exact(capacity)
            .map_err(|_| InvalidArgument("cannot allocate ring buffer"))?;
        Ok(Self {
            sample_rate_hz,
            buffer,
            capacity,
            total_samples_written: 0,
            last_timestamp_s: None,
        })
    }

    pub(crate) fn reset(&mut self) {
        self.buffer.clear();
        self.total_samples_written = 0;
        self.last_timestamp_s = None;
    }

    pub fn sample_rate_hz(&self) -> u32 {
        self.sample_rate_hz
    }

    pub fn capacity_samples(&self) -> usize {
        self.capacity
    }

    pub fn size(&self) -> usize {
        self.buffer.len()
    }

    pub fn total_samples_written(&self) -> u64 {
        self.total_samples_written
    }

    pub fn duration_s(&self) -> f64 {
        self.size() as f64 / f64::from(self.sample_rate_hz)
    }

    /// The timestamp checks `append` runs before it reads any sample.
    ///
    /// # Errors
    /// Rejects negative, non-finite or decreasing timestamps.
    pub fn check_timestamp(&self, timestamp_s: f64) -> Result<(), InvalidArgument> {
        check_timestamp(timestamp_s, self.last_timestamp_s)
    }

    /// Append mono samples at a monotonic source timestamp.
    ///
    /// # Errors
    /// Rejects invalid timestamps, non-finite samples and sample counter overflow
    /// before changing the buffer.
    pub fn append(&mut self, samples: &[f32], timestamp_s: f64) -> Result<(), InvalidArgument> {
        self.check_timestamp(timestamp_s)?;
        if !samples.iter().all(|sample| sample.is_finite()) {
            return Err(InvalidArgument("samples must be finite"));
        }
        self.total_samples_written = self
            .total_samples_written
            .checked_add(samples.len() as u64)
            .ok_or(InvalidArgument("sample counter overflow"))?;
        self.last_timestamp_s = Some(timestamp_s);
        let (_, newest) = samples.split_at(samples.len().saturating_sub(self.capacity));
        let keep = self.capacity - newest.len();
        self.buffer.drain(..self.size().saturating_sub(keep));
        self.buffer.extend(newest);
        Ok(())
    }

    /// Return up to the latest `duration_s` of samples in chronological order.
    ///
    /// # Errors
    /// As for [`Self::window_ending_at`].
    pub fn latest(&self, duration_s: f64) -> Result<Vec<f32>, InvalidArgument> {
        self.window_ending_at(self.total_samples_written, duration_s)
    }

    /// Return up to `duration_s` of samples ending before the absolute `sample_index`.
    ///
    /// # Errors
    /// The duration must be positive and round to a finite sample count in `i64`.
    pub fn window_ending_at(
        &self,
        sample_index: u64,
        duration_s: f64,
    ) -> Result<Vec<f32>, InvalidArgument> {
        if duration_s <= 0.0 {
            return Err(InvalidArgument("duration_s must be positive"));
        }
        let sample_count = round_to_int(duration_s * f64::from(self.sample_rate_hz))?;
        let end = sample_index.min(self.total_samples_written);
        Ok(self.samples_range(end.saturating_sub(sample_count as u64), end))
    }

    /// Return stored samples in the half-open absolute range `[start_index, end_index)`.
    pub fn samples_range(&self, start_index: u64, end_index: u64) -> Vec<f32> {
        let earliest = self.total_samples_written - self.size() as u64;
        let lo = start_index.max(earliest);
        let hi = end_index.min(self.total_samples_written);
        if hi <= lo {
            return Vec::new();
        }
        // Both offsets are bounded by the number of samples retained, even on wasm32.
        let start = (lo - earliest) as usize;
        let count = (hi - lo) as usize;
        // Copy each contiguous part in bulk, including when the window wraps.
        let (head, tail) = self.buffer.as_slices();
        let (_, tail) = tail.split_at(start.saturating_sub(head.len()));
        let (_, head) = head.split_at(start.min(head.len()));
        let (first, _) = head.split_at(count.min(head.len()));
        let (second, _) = tail.split_at(count - first.len());
        [first, second].concat()
    }

    /// Return the latest `sample_count` samples (at most `size`) in chronological order.
    pub fn latest_samples(&self, sample_count: usize) -> Vec<f32> {
        let end = self.total_samples_written;
        self.samples_range(end.saturating_sub(sample_count as u64), end)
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
    last_timestamp_s: Option<f64>,
}

impl FrameScheduler {
    /// # Errors
    /// The rate and hop duration must be positive and the rounded hop must fit `i64`.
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
            last_timestamp_s: None,
        })
    }

    pub fn sample_rate_hz(&self) -> u32 {
        self.sample_rate_hz
    }

    pub(crate) fn reset(&mut self) {
        self.samples_seen = 0;
        self.last_timestamp_s = None;
    }

    pub fn hop_samples(&self) -> u64 {
        self.hop_samples
    }

    pub fn samples_seen(&self) -> u64 {
        self.samples_seen
    }

    /// Advance by one chunk whose timestamp is the first sample's time.
    ///
    /// # Errors
    /// Rejects negative, non-finite or decreasing timestamps, sample clock overflow
    /// and chunks whose frame list cannot be allocated.
    pub fn accept(
        &mut self,
        sample_count: u64,
        timestamp_s: f64,
    ) -> Result<Vec<FramePosition>, InvalidArgument> {
        check_timestamp(timestamp_s, self.last_timestamp_s)?;
        let chunk_start = self.samples_seen;
        let chunk_end = chunk_start
            .checked_add(sample_count)
            .ok_or(InvalidArgument("sample counter overflow"))?;
        // A frame belongs to the chunk containing its first sample. Both
        // endpoints round up so a partial hop is emitted exactly once.
        let first = chunk_start.div_ceil(self.hop_samples);
        let end = chunk_end.div_ceil(self.hop_samples);
        let count = usize::try_from(end - first)
            .map_err(|_| InvalidArgument("too many frames in one chunk"))?;
        let mut frames = Vec::new();
        frames
            .try_reserve_exact(count)
            .map_err(|_| InvalidArgument("cannot allocate frame positions"))?;
        for packet_index in first..end {
            // The last scheduled sample is strictly below chunk_end.
            let sample_index = packet_index * self.hop_samples;
            let offset = sample_index - chunk_start;
            frames.push(FramePosition {
                packet_index,
                sample_index,
                timestamp_s: timestamp_s + (offset as f64 / f64::from(self.sample_rate_hz)),
            });
        }
        self.last_timestamp_s = Some(timestamp_s);
        self.samples_seen = chunk_end;
        Ok(frames)
    }
}
