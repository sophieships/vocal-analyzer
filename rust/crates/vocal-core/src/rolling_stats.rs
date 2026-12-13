//! Rolling-window pitch statistics over the live pitch estimates.
//!
//! Ambiguous frames leave the pitch distribution but stay in the voiced
//! fraction. The percentiles, the mean, the median and the standard deviations follow
//! NumPy's algorithms (`vocal_core::numeric`), bit for bit. NumPy's `log2` is the
//! platform's and this crate's is `libm::log2`, so `std_dev_semitones` agrees with the
//! committed reference packets to the rounding of `log2`.

use std::collections::VecDeque;

use crate::InvalidArgument;
use crate::numeric::{mean, median, percentile, std};
use crate::pitch::PitchEstimate;
use crate::rounding::python_round;

/// The analyzer's default (`min_voiced_frames=3`).
pub const DEFAULT_MIN_VOICED_FRAMES: usize = 3;

/// One timestamped preview pitch frame for rolling summaries.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct PitchFrame {
    pub timestamp_s: f64,
    pub f0_hz: Option<f64>,
    pub voiced: bool,
    pub confidence: f64,
    pub window_duration_s: f64,
    pub ambiguous: bool,
}

/// `RealtimeRollingMetrics`: trailing-window pitch distribution and voicing statistics.
///
/// `summarize_frames_unrounded` returns the published floats before the reference's
/// `round(..., 1/2/3)`; `rounded` applies those roundings, the only place they happen.
#[derive(Debug, Clone, PartialEq)]
pub struct RealtimeRollingMetrics {
    pub window_duration_s: f64,
    pub confidence: &'static str,
    pub reasons: Vec<&'static str>,
    pub median_f0_hz: Option<f64>,
    pub p5_f0_hz: Option<f64>,
    pub p25_f0_hz: Option<f64>,
    pub p75_f0_hz: Option<f64>,
    pub p95_f0_hz: Option<f64>,
    pub iqr_f0_hz: Option<f64>,
    pub std_dev_semitones: Option<f64>,
    pub pitch_dynamism_quotient: Option<f64>,
    pub percentage_voiced: Option<f64>,
}

impl RealtimeRollingMetrics {
    fn unavailable(
        window_duration_s: f64,
        reason: &'static str,
        percentage_voiced: Option<f64>,
    ) -> Self {
        Self {
            window_duration_s,
            confidence: "unavailable",
            reasons: vec![reason],
            median_f0_hz: None,
            p5_f0_hz: None,
            p25_f0_hz: None,
            p75_f0_hz: None,
            p95_f0_hz: None,
            iqr_f0_hz: None,
            std_dev_semitones: None,
            pitch_dynamism_quotient: None,
            percentage_voiced,
        }
    }

    /// The published metrics: each float rounded as the reference rounds it.
    pub fn rounded(self) -> Self {
        let round = |digits| move |value| python_round(value, digits);
        Self {
            median_f0_hz: self.median_f0_hz.map(round(1)),
            p5_f0_hz: self.p5_f0_hz.map(round(1)),
            p25_f0_hz: self.p25_f0_hz.map(round(1)),
            p75_f0_hz: self.p75_f0_hz.map(round(1)),
            p95_f0_hz: self.p95_f0_hz.map(round(1)),
            iqr_f0_hz: self.iqr_f0_hz.map(round(1)),
            std_dev_semitones: self.std_dev_semitones.map(round(2)),
            pitch_dynamism_quotient: self.pitch_dynamism_quotient.map(round(3)),
            percentage_voiced: self.percentage_voiced.map(round(3)),
            ..self
        }
    }
}

/// Rolling-window pitch statistics; only the window's frames and the last timestamp are
/// kept.
#[derive(Debug, Clone)]
pub struct RollingPitchStats {
    window_duration_s: f64,
    min_voiced_frames: usize,
    frames: VecDeque<PitchFrame>,
}

impl RollingPitchStats {
    /// # Errors
    /// Requires a finite, positive window and at least one voiced frame for a reading.
    pub fn new(window_duration_s: f64, min_voiced_frames: usize) -> Result<Self, InvalidArgument> {
        if !window_duration_s.is_finite() || window_duration_s <= 0.0 {
            return Err(InvalidArgument(
                "window_duration_s must be finite and positive",
            ));
        }
        if min_voiced_frames == 0 {
            return Err(InvalidArgument(
                "min_voiced_frames must be a positive integer",
            ));
        }
        Ok(Self {
            window_duration_s,
            min_voiced_frames,
            frames: VecDeque::new(),
        })
    }

    pub fn window_duration_s(&self) -> f64 {
        self.window_duration_s
    }

    pub fn min_voiced_frames(&self) -> usize {
        self.min_voiced_frames
    }

    pub fn rolling_frame_count(&self) -> usize {
        self.frames.len()
    }

    /// Add one preview pitch estimate at a monotonic frame timestamp.
    ///
    /// # Errors
    /// Rejects a negative, non-finite or decreasing timestamp, invalid confidence
    /// or window duration, and a non-positive or non-finite voiced F0.
    pub fn add(
        &mut self,
        timestamp_s: f64,
        estimate: &PitchEstimate,
    ) -> Result<(), InvalidArgument> {
        let frame = frame_from_estimate(timestamp_s, estimate)?;
        if self
            .frames
            .back()
            .is_some_and(|last| frame.timestamp_s < last.timestamp_s)
        {
            return Err(InvalidArgument("timestamp_s must be monotonic"));
        }
        self.frames.push_back(frame);
        self.trim_expired(frame.timestamp_s);
        Ok(())
    }

    /// Stats for the frames inside the trailing window.
    pub fn rolling_metrics(&self) -> RealtimeRollingMetrics {
        self.rolling_metrics_unrounded().rounded()
    }

    /// `rolling_metrics` before the reference's roundings of the published floats.
    pub fn rolling_metrics_unrounded(&self) -> RealtimeRollingMetrics {
        let frames: Vec<PitchFrame> = self.frames.iter().copied().collect();
        summarize_frames_unrounded(
            &frames,
            self.window_duration_s,
            self.min_voiced_frames,
            "trailing_window",
        )
    }

    fn trim_expired(&mut self, latest_timestamp_s: f64) {
        let cutoff_s = latest_timestamp_s - self.window_duration_s;
        while self
            .frames
            .front()
            .is_some_and(|frame| frame.timestamp_s < cutoff_s)
        {
            self.frames.pop_front();
        }
    }
}

fn frame_from_estimate(
    timestamp_s: f64,
    estimate: &PitchEstimate,
) -> Result<PitchFrame, InvalidArgument> {
    if !timestamp_s.is_finite() || timestamp_s < 0.0 {
        return Err(InvalidArgument(
            "timestamp_s must be finite and non-negative",
        ));
    }
    let confidence = estimate.confidence;
    if !confidence.is_finite() || !(0.0..=1.0).contains(&confidence) {
        return Err(InvalidArgument("confidence must be between 0.0 and 1.0"));
    }
    let window_duration_s = estimate.window_duration_s;
    if !window_duration_s.is_finite() || window_duration_s <= 0.0 {
        return Err(InvalidArgument(
            "window_duration_s must be finite and positive",
        ));
    }
    let f0_hz = if estimate.voiced {
        estimate.f0_hz
    } else {
        None
    };
    if f0_hz.is_some_and(|f0| !f0.is_finite() || f0 <= 0.0) {
        return Err(InvalidArgument("f0_hz must be finite and positive"));
    }
    Ok(PitchFrame {
        timestamp_s,
        f0_hz,
        voiced: estimate.voiced,
        confidence,
        window_duration_s,
        ambiguous: estimate.prior_override,
    })
}

/// The window's summary, with `success_reason` on success.
pub fn summarize_frames(
    frames: &[PitchFrame],
    window_duration_s: f64,
    min_voiced_frames: usize,
    success_reason: &'static str,
) -> RealtimeRollingMetrics {
    summarize_frames_unrounded(frames, window_duration_s, min_voiced_frames, success_reason)
        .rounded()
}

/// `summarize_frames` before the roundings of the published floats. The rounded
/// `eligible_voiced_fraction` the confidence label reads is an input, so it stays rounded.
pub fn summarize_frames_unrounded(
    frames: &[PitchFrame],
    window_duration_s: f64,
    min_voiced_frames: usize,
    success_reason: &'static str,
) -> RealtimeRollingMetrics {
    if frames.is_empty() {
        return RealtimeRollingMetrics::unavailable(window_duration_s, "warming_up", None);
    }
    let eligible: Vec<&PitchFrame> = frames.iter().filter(|frame| !frame.ambiguous).collect();
    let voiced_f0: Vec<f64> = eligible
        .iter()
        .filter(|frame| frame.voiced)
        .filter_map(|frame| frame.f0_hz)
        .collect();
    let confidences: Vec<f64> = eligible.iter().map(|frame| frame.confidence).collect();
    let count = frames.len() as f64;
    let voiced_count = frames.iter().filter(|frame| frame.voiced).count() as f64;
    let percentage_voiced = voiced_count / count;
    let eligible_voiced_fraction = python_round(voiced_f0.len() as f64 / count, 3);
    let insufficient = || {
        RealtimeRollingMetrics::unavailable(
            window_duration_s,
            "insufficient_voiced_frames",
            Some(percentage_voiced),
        )
    };
    if voiced_f0.len() < min_voiced_frames.max(1) {
        return insufficient();
    }

    let Ok(&[p5, p25, median_f0, p75, p95]) =
        percentile(&voiced_f0, &[5.0, 25.0, 50.0, 75.0, 95.0]).as_deref()
    else {
        return insufficient();
    };
    let pitch_mean = mean(&voiced_f0);
    let pitch_std = std(&voiced_f0);
    let pitch_dynamism_quotient = (pitch_mean > 0.0).then(|| pitch_std / pitch_mean);

    RealtimeRollingMetrics {
        window_duration_s,
        confidence: confidence_label(eligible_voiced_fraction, &confidences),
        reasons: vec![success_reason],
        median_f0_hz: Some(median_f0),
        p5_f0_hz: Some(p5),
        p25_f0_hz: Some(p25),
        p75_f0_hz: Some(p75),
        p95_f0_hz: Some(p95),
        iqr_f0_hz: Some(p75 - p25),
        std_dev_semitones: Some(std_dev_semitones(&voiced_f0)),
        pitch_dynamism_quotient,
        percentage_voiced: Some(percentage_voiced),
    }
}

/// `_std_dev_semitones`: the population standard deviation of the voiced values in
/// semitones from their median.
pub(crate) fn std_dev_semitones(voiced_values: &[f64]) -> f64 {
    if voiced_values.is_empty() {
        return 0.0;
    }
    let median_f0 = median(voiced_values);
    if median_f0 <= 0.0 {
        return 0.0;
    }
    let semitones: Vec<f64> = voiced_values
        .iter()
        .map(|value| 12.0 * libm::log2(value / median_f0))
        .collect();
    std(&semitones)
}

pub fn confidence_label(percentage_voiced: f64, confidences: &[f64]) -> &'static str {
    let mean_confidence = if confidences.is_empty() {
        0.0
    } else {
        mean(confidences)
    };
    if percentage_voiced >= 0.75 && mean_confidence >= 0.70 {
        "high"
    } else if percentage_voiced >= 0.40 && mean_confidence >= 0.45 {
        "moderate"
    } else {
        "low"
    }
}
