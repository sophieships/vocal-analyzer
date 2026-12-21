//! Experimental live resonance: per-frame LPC formants medianed over a trailing window.
//!
//! The streaming accumulator the analyzer feeds with the decimated 16 kHz stream, the
//! voiced-frame gate and the median aggregation. The binding composes the batch
//! `estimate_live_resonance`, an offline oracle that nothing live calls, from
//! `voiced_frame_formants` and `median_resonance_estimate`.

use std::collections::VecDeque;

use crate::InvalidArgument;
use crate::formant_peaks::{
    DEFAULT_FORMANT_CEILING_HZ, MIN_VOICED_CONFIDENCE, PeakFilter, SHIPPED_PEAK_FILTER,
    estimate_frame_formants,
};
use crate::numeric::{median, polyfit_linear};
use crate::pitch::{PitchOptions, estimate_f0};
use crate::ring_buffer::{FrameScheduler, MonoRingBuffer};
use crate::rounding::{python_round, round_to_int};

/// The estimator ID the live resonance estimate is stamped with; it never changes.
pub const LIVE_RESONANCE_ESTIMATOR: &str = "live_lpc_f1_f3_v1";

pub const MIN_RESONANCE_WINDOW_S: f64 = 0.120;
pub const FRAME_DURATION_S: f64 = 0.030;
pub const HOP_DURATION_S: f64 = 0.020;
pub const RESONANCE_WINDOW_S: f64 = 0.300;

/// `RealtimeResonanceEstimate`, with the fields of its `to_dict`.
///
/// The `_unrounded` functions return the values before rounding to 0.1 Hz; `rounded`
/// applies it, the only place it happens.
#[derive(Debug, Clone, PartialEq)]
pub struct RealtimeResonanceEstimate {
    pub confidence: &'static str,
    pub reasons: Vec<&'static str>,
    pub f1_median_hz: Option<f64>,
    pub f2_median_hz: Option<f64>,
    pub f3_median_hz: Option<f64>,
    pub formant_dispersion_hz: Option<f64>,
}

impl RealtimeResonanceEstimate {
    /// The published estimate: each value rounded to 0.1 Hz.
    pub fn rounded(self) -> Self {
        let round = |value| python_round(value, 1);
        Self {
            f1_median_hz: self.f1_median_hz.map(round),
            f2_median_hz: self.f2_median_hz.map(round),
            f3_median_hz: self.f3_median_hz.map(round),
            formant_dispersion_hz: self.formant_dispersion_hz.map(round),
            ..self
        }
    }
}

fn unavailable(reason: &'static str) -> RealtimeResonanceEstimate {
    RealtimeResonanceEstimate {
        confidence: "unavailable",
        reasons: vec![reason],
        f1_median_hz: None,
        f2_median_hz: None,
        f3_median_hz: None,
        formant_dispersion_hz: None,
    }
}

/// One voiced frame's (F1, F2, F3), or `None` when the pitch gate or the LPC pick
/// rejects it.
///
/// # Errors
/// Propagates invalid pitch or formant analysis inputs.
pub fn voiced_frame_formants(
    frame: &[f64],
    sample_rate_hz: u32,
    formant_ceiling_hz: f64,
    min_rms: f64,
    peak_filter: &PeakFilter,
) -> Result<Option<[f64; 3]>, InvalidArgument> {
    let options = PitchOptions {
        min_rms,
        ..PitchOptions::default()
    };
    let pitch = estimate_f0(frame, sample_rate_hz, &options)?;
    if !pitch.voiced || pitch.confidence < MIN_VOICED_CONFIDENCE {
        return Ok(None);
    }
    estimate_frame_formants(
        frame,
        sample_rate_hz,
        formant_ceiling_hz,
        min_rms,
        peak_filter,
    )
}

/// Median the accumulated per-frame formant rows into one estimate.
pub fn median_resonance_estimate(
    formant_rows: &[[f64; 3]],
    formant_ceiling_hz: f64,
    min_voiced_frames: usize,
) -> RealtimeResonanceEstimate {
    median_resonance_estimate_unrounded(formant_rows, formant_ceiling_hz, min_voiced_frames)
        .rounded()
}

/// `median_resonance_estimate` before the rounding of its values.
pub fn median_resonance_estimate_unrounded(
    formant_rows: &[[f64; 3]],
    formant_ceiling_hz: f64,
    min_voiced_frames: usize,
) -> RealtimeResonanceEstimate {
    if formant_rows.len() < min_voiced_frames {
        return unavailable("insufficient_voiced_frames");
    }
    let mut columns = [(); 3].map(|()| Vec::with_capacity(formant_rows.len()));
    for row in formant_rows {
        for (column, &value) in columns.iter_mut().zip(row) {
            column.push(value);
        }
    }
    let [f1, f2, f3] = columns.map(|column| median(&column));
    if !(90.0 < f1 && f1 < f2 && f2 < f3 && f3 < formant_ceiling_hz) {
        return unavailable("insufficient_signal");
    }
    let dispersion = formant_dispersion(f1, f2, f3);
    RealtimeResonanceEstimate {
        confidence: "low",
        reasons: vec!["experimental", "trailing_window"],
        f1_median_hz: Some(f1),
        f2_median_hz: Some(f2),
        f3_median_hz: Some(f3),
        formant_dispersion_hz: Some(dispersion),
    }
}

/// The slope of F1 to F3 against 1, 2, 3 (`np.polyfit(..., deg=1)`).
fn formant_dispersion(f1: f64, f2: f64, f3: f64) -> f64 {
    // Two distinct x values, so the fit cannot fail.
    polyfit_linear(&[1.0, 2.0, 3.0], &[f1, f2, f3]).map_or(f64::NAN, |(slope, _)| slope)
}

/// The accumulator's settings, with the reference's defaults.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct ResonanceConfig {
    pub window_duration_s: f64,
    pub formant_ceiling_hz: f64,
    pub min_voiced_frames: usize,
    pub peak_filter: PeakFilter,
}

impl Default for ResonanceConfig {
    fn default() -> Self {
        Self {
            window_duration_s: RESONANCE_WINDOW_S,
            formant_ceiling_hz: DEFAULT_FORMANT_CEILING_HZ,
            min_voiced_frames: 3,
            peak_filter: SHIPPED_PEAK_FILTER,
        }
    }
}

/// Trailing-window live resonance from per-frame LPC formant estimates: each new 30 ms
/// sub-frame (20 ms hop) is analyzed once, and `metrics` medians the voiced rows of the
/// trailing window.
#[derive(Debug, Clone)]
pub struct StreamingResonanceAccumulator {
    sample_rate_hz: u32,
    config: ResonanceConfig,
    frame_size: usize,
    buffer: MonoRingBuffer,
    scheduler: FrameScheduler,
    /// (frame timestamp, formant row or `None`) over the trailing window.
    rows: VecDeque<(f64, Option<[f64; 3]>)>,
    samples_seen: u64,
}

impl StreamingResonanceAccumulator {
    /// # Errors
    /// Rejects invalid rates, window durations, formant ceilings or frame counts.
    pub fn new(sample_rate_hz: u32, config: ResonanceConfig) -> Result<Self, InvalidArgument> {
        if sample_rate_hz == 0 {
            return Err(InvalidArgument("sample_rate_hz must be positive"));
        }
        if !config.window_duration_s.is_finite() || config.window_duration_s <= 0.0 {
            return Err(InvalidArgument(
                "window_duration_s must be finite and positive",
            ));
        }
        if !config.formant_ceiling_hz.is_finite() || config.formant_ceiling_hz <= 0.0 {
            return Err(InvalidArgument(
                "formant_ceiling_hz must be finite and positive",
            ));
        }
        if config.min_voiced_frames == 0 {
            return Err(InvalidArgument(
                "min_voiced_frames must be a positive integer",
            ));
        }
        let frame_size = round_to_int(FRAME_DURATION_S * f64::from(sample_rate_hz))?.max(1);
        let buffer_s = config.window_duration_s.max(FRAME_DURATION_S).max(1.0);
        Ok(Self {
            sample_rate_hz,
            config,
            frame_size: frame_size as usize,
            buffer: MonoRingBuffer::new(sample_rate_hz, buffer_s)?,
            scheduler: FrameScheduler::new(sample_rate_hz, HOP_DURATION_S)?,
            rows: VecDeque::new(),
            samples_seen: 0,
        })
    }

    pub fn frame_count(&self) -> usize {
        self.rows.len()
    }

    /// Feed decimated samples; LPC-analyze each newly completed sub-frame.
    ///
    /// # Errors
    /// Rejects invalid RMS thresholds and propagates buffer, clock or analysis errors.
    pub fn add_samples(&mut self, samples: &[f32], min_rms: f64) -> Result<(), InvalidArgument> {
        if !min_rms.is_finite() || min_rms < 0.0 {
            return Err(InvalidArgument("min_rms must be finite and non-negative"));
        }
        if samples.is_empty() {
            return Ok(());
        }
        let timestamp_s = self.samples_seen as f64 / f64::from(self.sample_rate_hz);
        self.samples_seen += samples.len() as u64;
        self.buffer.append(samples, timestamp_s)?;
        let hop = self.scheduler.hop_samples();
        for position in self.scheduler.accept(samples.len() as u64, timestamp_s)? {
            let end_sample = (position.sample_index + hop).min(self.buffer.total_samples_written());
            let frame = self.buffer.window_ending_at(end_sample, FRAME_DURATION_S)?;
            if frame.len() < self.frame_size {
                // A full 30 ms sub-frame has not accumulated yet (warming up).
                continue;
            }
            let frame: Vec<f64> = frame.into_iter().map(f64::from).collect();
            let row = voiced_frame_formants(
                &frame,
                self.sample_rate_hz,
                self.config.formant_ceiling_hz,
                min_rms,
                &self.config.peak_filter,
            )?;
            self.rows.push_back((position.timestamp_s, row));
            self.trim_expired(position.timestamp_s);
        }
        Ok(())
    }

    /// Median the voiced sub-frames in the trailing window into an estimate.
    pub fn metrics(&self) -> RealtimeResonanceEstimate {
        self.metrics_unrounded().rounded()
    }

    /// `metrics` before the rounding of its values.
    pub fn metrics_unrounded(&self) -> RealtimeResonanceEstimate {
        if self.rows.is_empty() {
            return unavailable("warming_up");
        }
        median_resonance_estimate_unrounded(
            &self.voiced_rows(),
            self.config.formant_ceiling_hz,
            self.config.min_voiced_frames,
        )
    }

    /// The voiced rows of the trailing window, oldest first: what `metrics` medians.
    pub fn voiced_rows(&self) -> Vec<[f64; 3]> {
        self.rows.iter().filter_map(|(_, row)| *row).collect()
    }

    fn trim_expired(&mut self, latest_timestamp_s: f64) {
        let cutoff_s = latest_timestamp_s - self.config.window_duration_s;
        while self
            .rows
            .front()
            .is_some_and(|&(timestamp_s, _)| timestamp_s < cutoff_s)
        {
            self.rows.pop_front();
        }
    }
}
