//! Batch energy detector on preprocessed 16 kHz mono PCM. Remeasure accepted
//! frames from the aligned original PCM when its Nyquist covers 11 kHz.

use crate::memo::{Caches, with_caches};
use crate::rounding::python_round;
use crate::sibilant_frames::{
    MIN_SAMPLE_RATE_HZ, MOMENT_BAND_HIGH_HZ, MOMENT_BAND_LOW_HZ, SibilantCandidateFrame,
    SibilantResult, SibilantSegment, aggregate_sibilant_segments, build_sibilant_frame_view,
    decide_sibilant_candidate_frame, form_sibilant_segments, median_of_medians, relative_db,
    sibilant_frame_frequency_view, sibilant_spectral_moments,
};

#[derive(Debug)]
pub struct Band {
    pub moments: SibilantResult,
    pub peak_freq_hz: f64,
    pub frame_count: usize,
}

fn peak(freqs: &[f64], power: &[f64], high: f64) -> f64 {
    let mut best = (0.0, 0.0);
    for (&f, &p) in freqs.iter().zip(power) {
        if (MOMENT_BAND_LOW_HZ..=high).contains(&f) && p > best.0 {
            best = (p, f);
        }
    }
    best.1
}

fn frame_index(frame: &SibilantCandidateFrame) -> usize {
    (frame.start_time * 100.0).round() as usize
}

fn summarize(segments: &[SibilantSegment], peaks: &[f64]) -> Option<Band> {
    Some(Band {
        moments: aggregate_sibilant_segments(segments, "energy")?,
        peak_freq_hz: python_round(
            median_of_medians(segments, |f| peaks.get(frame_index(f)).copied())?,
            1,
        ),
        frame_count: segments.iter().map(|s| s.frames.len()).sum(),
    })
}

fn detect(
    pcm: &[f64],
    voiced: &[f64],
    peaks: &mut Vec<f64>,
    windows: &[[f64; 2]],
) -> Vec<SibilantSegment> {
    let mut loudest = 0.0_f64;
    let mut candidates = Vec::new();
    for (i, frame) in pcm.windows(400).step_by(160).enumerate() {
        let Some(view) = build_sibilant_frame_view(frame, 16000.0, i as f64 / 100.0) else {
            continue;
        };
        loudest = loudest.max(view.high_power);
        if !windows.is_empty()
            && !windows
                .iter()
                .any(|&[start, end]| (start..=end).contains(&view.center_time))
        {
            continue;
        }
        let tolerance = 0.015 + 1e-9;
        let index = voiced.partition_point(|&t| t < view.center_time - tolerance);
        if voiced
            .get(index)
            .is_some_and(|&t| t <= view.center_time + tolerance)
        {
            continue;
        }
        // Defer the recording-relative gate, retaining only candidate scalars.
        if let Some(candidate) = decide_sibilant_candidate_frame(&view, view.high_power) {
            candidates.push((candidate, view.high_power));
            peaks.resize(i, 0.0);
            peaks.push(peak(&view.freqs, &view.power, MOMENT_BAND_HIGH_HZ));
        }
    }
    let frames: Vec<_> = candidates
        .into_iter()
        .filter_map(|(mut frame, power)| {
            frame.high_band_db_relative = relative_db(power, loudest)?;
            Some(frame)
        })
        .collect();
    form_sibilant_segments(&frames)
}

#[derive(Debug, Default)]
pub struct Detector {
    segments: Vec<SibilantSegment>,
    peaks: Vec<f64>,
    standard: Option<Band>,
}

impl Detector {
    /// Blocks overlap by a frame. Only starts in the non-overlapping prefix belong to this block.
    fn remeasure(&mut self, source: &[f64], rate: f64, offset: usize, end: usize) {
        let segments = &mut self.segments;
        let peaks = &mut self.peaks;
        let size = (0.025 * rate).round_ties_even() as usize;
        for segment in segments.iter_mut() {
            segment.frames.retain_mut(|frame| {
                let start = (frame.start_time * rate).round_ties_even() as usize;
                if start < offset || (end != 0 && start >= end) {
                    return true;
                }
                let start = start - offset;
                // The original recording can end inside the last detected frame.
                let Some(samples) = source.get(start..start.saturating_add(size).min(source.len()))
                else {
                    return false;
                };
                let Some((hz, power)) = sibilant_frame_frequency_view(samples, rate) else {
                    return false;
                };
                let Some(moments) =
                    sibilant_spectral_moments(&hz, &power, MOMENT_BAND_LOW_HZ, 11000.0)
                else {
                    return false;
                };
                (
                    frame.center_of_gravity_hz,
                    frame.spread_hz,
                    frame.skewness,
                    frame.kurtosis,
                ) = moments;
                let Some(slot) = peaks.get_mut(frame_index(frame)) else {
                    return false;
                };
                *slot = peak(&hz, &power, 11000.0);
                true
            });
        }
        segments.retain(|s| !s.frames.is_empty());
    }

    /// Start a recording at offset zero. For wide-band analysis, pass overlapping
    /// source blocks and use end zero to return both bands and finish the recording.
    pub fn block(
        &mut self,
        inputs: [&[f64]; 4],
        rate: f64,
        offset: usize,
        end: usize,
    ) -> [Option<Band>; 2] {
        let [pcm, voiced, source, windows] = inputs;
        with_caches(&mut Caches::default(), || {
            let (windows, remainder) = windows.as_chunks::<2>();
            if !rate.is_finite() || rate < f64::from(MIN_SAMPLE_RATE_HZ) || !remainder.is_empty() {
                *self = Self::default();
                return [None, None];
            }
            if offset == 0 {
                self.segments = detect(pcm, voiced, &mut self.peaks, windows);
                self.standard = summarize(&self.segments, &self.peaks);
            }
            let wide = if rate >= 22050.0 {
                self.remeasure(source, rate, offset, end);
                if end != 0 {
                    return [None, None];
                }
                summarize(&self.segments, &self.peaks)
            } else {
                None
            };
            [std::mem::take(self).standard, wide]
        })
    }
}

/// Optional flattened start/end pairs gate candidate centers before segment formation.
/// An unpaired endpoint invalidates both bands.
pub fn sibilant_batch(
    pcm: &[f64],
    voiced: &[f64],
    source: &[f64],
    rate: f64,
    windows: &[f64],
) -> [Option<Band>; 2] {
    Detector::default().block([pcm, voiced, source, windows], rate, 0, 0)
}
