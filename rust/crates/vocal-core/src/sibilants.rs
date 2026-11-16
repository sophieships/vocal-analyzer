//! Streaming sibilant candidate accumulation for realtime previews.
//!
//! Port of `src/vocal_analyzer/realtime/sibilants.py`; the frame and segment decisions
//! are `sibilant_frames`. Frame times are the reference's own float arithmetic, so the
//! trailing-window bookkeeping is exact.

use std::collections::VecDeque;

use crate::InvalidArgument;
use crate::sibilant_frames::{
    MIN_SAMPLE_RATE_HZ, SibilantCandidateFrame, SibilantResult,
    aggregate_sibilant_segments_unrounded, build_sibilant_frame_view,
    decide_sibilant_candidate_frame, form_sibilant_segments,
};

/// Rolling aggregate for heuristic sibilant-like fricative candidates; the fields are
/// `RealtimeSibilantEstimate.to_dict`'s keys.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct RealtimeSibilantEstimate {
    pub confidence: &'static str,
    pub reasons: &'static [&'static str],
    pub center_of_gravity_hz: Option<f64>,
    pub spread_hz: Option<f64>,
    pub skewness: Option<f64>,
    pub kurtosis: Option<f64>,
    pub segment_count: usize,
    pub total_duration_s: f64,
}

impl RealtimeSibilantEstimate {
    fn unavailable(reasons: &'static [&'static str]) -> Self {
        Self {
            confidence: "unavailable",
            reasons,
            center_of_gravity_hz: None,
            spread_hz: None,
            skewness: None,
            kurtosis: None,
            segment_count: 0,
            total_duration_s: 0.0,
        }
    }
}

const WARMING_UP: &[&str] = &["warming_up"];
const INSUFFICIENT_SIGNAL: &[&str] = &["insufficient_signal"];
const TRAILING_WINDOW: &[&str] = &["trailing_window"];

/// Accumulate frame-level sibilant decisions over a trailing window.
#[derive(Debug, Clone)]
pub struct StreamingSibilantAccumulator {
    sample_rate_hz: u32,
    window_duration_s: f64,
    frame_windows: VecDeque<(f64, f64)>,
    candidate_frames: VecDeque<SibilantCandidateFrame>,
    // Monotonic queue of (frame end, high-band power); its head is the loudest spectral
    // frame still inside the trailing window.
    peak_high_powers: VecDeque<(f64, f64)>,
    last_start_time_s: Option<f64>,
}

impl StreamingSibilantAccumulator {
    pub fn new(sample_rate_hz: u32, window_duration_s: f64) -> Result<Self, InvalidArgument> {
        if sample_rate_hz == 0 {
            return Err(InvalidArgument("sample_rate_hz must be positive"));
        }
        if !window_duration_s.is_finite() || window_duration_s <= 0.0 {
            return Err(InvalidArgument(
                "window_duration_s must be finite and positive",
            ));
        }
        Ok(Self {
            sample_rate_hz,
            window_duration_s,
            frame_windows: VecDeque::new(),
            candidate_frames: VecDeque::new(),
            peak_high_powers: VecDeque::new(),
            last_start_time_s: None,
        })
    }

    pub fn sample_rate_hz(&self) -> u32 {
        self.sample_rate_hz
    }

    pub fn window_duration_s(&self) -> f64 {
        self.window_duration_s
    }

    pub fn frame_count(&self) -> usize {
        self.frame_windows.len()
    }

    /// Add one frame decision and advance the trailing window.
    pub fn add_decision(
        &mut self,
        start_time_s: f64,
        end_time_s: f64,
        candidate: Option<SibilantCandidateFrame>,
    ) -> Result<(), InvalidArgument> {
        validate_time(start_time_s, "start_time_s must be finite and non-negative")?;
        validate_time(end_time_s, "end_time_s must be finite and non-negative")?;
        validate_decision_window(start_time_s, end_time_s, self.last_start_time_s)?;
        self.last_start_time_s = Some(start_time_s);
        if let Some(candidate) = candidate {
            if (candidate.start_time - start_time_s).abs() > 1e-9 {
                return Err(InvalidArgument(
                    "candidate start_time must match start_time_s",
                ));
            }
            if (candidate.end_time - end_time_s).abs() > 1e-9 {
                return Err(InvalidArgument("candidate end_time must match end_time_s"));
            }
            self.candidate_frames.push_back(candidate);
        }
        self.frame_windows.push_back((start_time_s, end_time_s));
        self.trim_expired(end_time_s);
        Ok(())
    }

    /// Classify and atomically add one raw frame to the trailing window; `is_voiced`
    /// vetoes the candidate while still tracking the frame's high-band power.
    pub fn add_samples(
        &mut self,
        frame: &[f64],
        start_time_s: f64,
        is_voiced: bool,
    ) -> Result<Option<SibilantCandidateFrame>, InvalidArgument> {
        validate_time(start_time_s, "start_time_s must be finite and non-negative")?;
        let end_time_s = start_time_s + frame.len() as f64 / f64::from(self.sample_rate_hz);
        validate_decision_window(start_time_s, end_time_s, self.last_start_time_s)?;
        let mut candidate = None;
        if self.sample_rate_hz >= MIN_SAMPLE_RATE_HZ
            && let Some(view) =
                build_sibilant_frame_view(frame, f64::from(self.sample_rate_hz), start_time_s)
        {
            self.track_high_power(view.end_time, view.high_power);
            if !is_voiced {
                candidate = decide_sibilant_candidate_frame(&view, self.peak_high_powers[0].1);
            }
        }
        self.add_decision(start_time_s, end_time_s, candidate)?;
        Ok(candidate)
    }

    /// Return the current rolling sibilant estimate.
    pub fn metrics(&self) -> RealtimeSibilantEstimate {
        self.estimate(SibilantResult::rounded)
    }

    /// `metrics` before the rounding of the moments and the total duration.
    pub fn metrics_unrounded(&self) -> RealtimeSibilantEstimate {
        self.estimate(|result| result)
    }

    fn estimate(&self, publish: fn(SibilantResult) -> SibilantResult) -> RealtimeSibilantEstimate {
        if self.sample_rate_hz < MIN_SAMPLE_RATE_HZ {
            return RealtimeSibilantEstimate::unavailable(INSUFFICIENT_SIGNAL);
        }
        if self.frame_windows.is_empty() {
            return RealtimeSibilantEstimate::unavailable(WARMING_UP);
        }
        let candidates: Vec<SibilantCandidateFrame> =
            self.candidate_frames.iter().copied().collect();
        let segments = form_sibilant_segments(&candidates);
        let Some(result) = aggregate_sibilant_segments_unrounded(&segments, "energy").map(publish)
        else {
            return RealtimeSibilantEstimate::unavailable(INSUFFICIENT_SIGNAL);
        };
        RealtimeSibilantEstimate {
            confidence: if result.segment_count >= 3 {
                "moderate"
            } else {
                "low"
            },
            reasons: TRAILING_WINDOW,
            center_of_gravity_hz: Some(result.center_of_gravity_hz),
            spread_hz: Some(result.spread_hz),
            skewness: Some(result.skewness),
            kurtosis: Some(result.kurtosis),
            segment_count: result.segment_count,
            total_duration_s: result.total_duration_s,
        }
    }

    fn trim_expired(&mut self, latest_end_time_s: f64) {
        // The peak deque is trimmed only by its single reader, `add_samples`, with the
        // same cutoff right before the read.
        let cutoff_s = latest_end_time_s - self.window_duration_s;
        while self
            .frame_windows
            .front()
            .is_some_and(|&(_, end)| end < cutoff_s)
        {
            self.frame_windows.pop_front();
        }
        while self
            .candidate_frames
            .front()
            .is_some_and(|frame| frame.end_time < cutoff_s)
        {
            self.candidate_frames.pop_front();
        }
    }

    fn track_high_power(&mut self, end_time_s: f64, high_power: f64) {
        let cutoff_s = end_time_s - self.window_duration_s;
        while self
            .peak_high_powers
            .front()
            .is_some_and(|&(end, _)| end < cutoff_s)
        {
            self.peak_high_powers.pop_front();
        }
        while self
            .peak_high_powers
            .back()
            .is_some_and(|&(_, power)| power <= high_power)
        {
            self.peak_high_powers.pop_back();
        }
        self.peak_high_powers.push_back((end_time_s, high_power));
    }
}

fn validate_time(value: f64, error: &'static str) -> Result<(), InvalidArgument> {
    if !value.is_finite() || value < 0.0 {
        return Err(InvalidArgument(error));
    }
    Ok(())
}

fn validate_decision_window(
    start_time_s: f64,
    end_time_s: f64,
    last_start_time_s: Option<f64>,
) -> Result<(), InvalidArgument> {
    if end_time_s <= start_time_s {
        return Err(InvalidArgument(
            "end_time_s must be greater than start_time_s",
        ));
    }
    if last_start_time_s.is_some_and(|last| start_time_s < last) {
        return Err(InvalidArgument("start_time_s must be monotonic"));
    }
    Ok(())
}
