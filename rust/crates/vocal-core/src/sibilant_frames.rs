//! The sibilant frame and segment decisions the live accumulator reuses.
//!
//! Port of the parts of `src/vocal_analyzer/engine/sibilants.py` that
//! the live accumulator uses: `MIN_SAMPLE_RATE_HZ`, `SibilantCandidateFrame`,
//! `build_sibilant_frame_view` (with `sibilant_frame_frequency_view`, `_band_power` and
//! `_zero_crossing_rate`), `decide_sibilant_candidate_frame` (with
//! `sibilant_spectral_moments` and `_band_flatness`), `form_sibilant_segments` (with
//! `merge_sibilant_candidate_frames`) and `aggregate_sibilant_segments` (with
//! `_segment_median`). Saved analysis keeps calling the Python; this copy is held to it by
//! `tests/test_rust_core/test_sibilant_frames_parity.py` (ADR 0012, Risks).
//!
//! The live path always passes `voiced_times=np.array([])`, for which
//! `is_near_voiced_time` returns `False` before it reads anything, so the voiced-time
//! veto is not ported and `decide_sibilant_candidate_frame` takes no `voiced_times`; the
//! binding accepts the keyword and raises on a non-empty array.
//!
//! Band sums are NumPy's pairwise sums over the masked bins, in bin order; `np.power`,
//! `np.log`, `np.exp` and `np.log10` call the platform's `pow`, `log`, `exp` and `log10`,
//! here `libm`'s, so the moments agree with NumPy to rounding.

use crate::fft;
use crate::numeric::{hamming, mean, median, rfftfreq, sum};
use crate::rounding::python_round;

pub const MIN_SAMPLE_RATE_HZ: u32 = 16_000;
pub const HIGH_BAND_LOW_HZ: f64 = 4_000.0;
pub const HIGH_BAND_HIGH_HZ: f64 = 8_000.0;
pub const MOMENT_BAND_LOW_HZ: f64 = 1_000.0;
pub const MOMENT_BAND_HIGH_HZ: f64 = 8_000.0;
pub const MIN_HIGH_BAND_RATIO: f64 = 0.5;
pub const MAX_MOMENT_BAND_FLATNESS: f64 = 0.45;
pub const MIN_RELATIVE_HIGH_BAND_DB: f64 = -50.0;
pub const MIN_ZERO_CROSSING_RATE: f64 = 3_000.0;
pub const MIN_SEGMENT_DURATION_S: f64 = 0.040;
pub const MAX_SEGMENT_GAP_S: f64 = 0.010;
pub const MIN_SIBILANT_COG_HZ: f64 = 4_500.0;

/// One accepted high-frequency fricative candidate frame.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct SibilantCandidateFrame {
    pub start_time: f64,
    pub end_time: f64,
    pub center_time: f64,
    pub center_of_gravity_hz: f64,
    pub spread_hz: f64,
    pub skewness: f64,
    pub kurtosis: f64,
    pub high_band_ratio: f64,
    pub high_band_db_relative: f64,
    pub zero_crossing_rate: f64,
}

/// Reusable spectral view for one fixed-duration sibilant frame.
#[derive(Debug, Clone, PartialEq)]
pub struct SibilantFrameSpectralView {
    pub start_time: f64,
    pub end_time: f64,
    pub center_time: f64,
    pub freqs: Vec<f64>,
    pub power: Vec<f64>,
    pub high_power: f64,
    pub total_power: f64,
    pub zero_crossing_rate: f64,
}

/// Merged candidate frames that form one sibilant-like segment.
#[derive(Debug, Clone, PartialEq)]
pub struct SibilantSegment {
    pub start_time: f64,
    pub end_time: f64,
    pub frames: Vec<SibilantCandidateFrame>,
}

impl SibilantSegment {
    pub fn duration(&self) -> f64 {
        self.end_time - self.start_time
    }
}

/// `SibilantResult`: aggregate spectral moments. `aggregate_sibilant_segments_unrounded`
/// returns them before the reference's rounding; `rounded` applies it, the only place it
/// happens.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct SibilantResult {
    pub center_of_gravity_hz: f64,
    pub spread_hz: f64,
    pub skewness: f64,
    pub kurtosis: f64,
    pub segment_count: usize,
    pub total_duration_s: f64,
    pub method: &'static str,
}

impl SibilantResult {
    /// The published result: the moments and the total duration rounded as the reference
    /// rounds them.
    pub fn rounded(self) -> Self {
        Self {
            center_of_gravity_hz: python_round(self.center_of_gravity_hz, 1),
            spread_hz: python_round(self.spread_hz, 1),
            skewness: python_round(self.skewness, 3),
            kurtosis: python_round(self.kurtosis, 3),
            total_duration_s: python_round(self.total_duration_s, 3),
            ..self
        }
    }
}

fn zero_crossing_rate(frame: &[f64], sample_rate_hz: f64) -> f64 {
    if frame.len() < 2 {
        return 0.0;
    }
    let crossings = frame
        .windows(2)
        .filter(|pair| pair[1].is_sign_negative() != pair[0].is_sign_negative())
        .count();
    crossings as f64 / (frame.len() as f64 / sample_rate_hz)
}

/// `sibilant_frame_frequency_view`: Hamming-windowed power spectrum and its bin
/// frequencies, `None` when no bin is positive or one is not finite.
pub fn sibilant_frame_frequency_view(
    frame: &[f64],
    sample_rate_hz: f64,
) -> Option<(Vec<f64>, Vec<f64>)> {
    let window = hamming(frame.len());
    let windowed: Vec<f64> = frame
        .iter()
        .zip(&window)
        .map(|(sample, weight)| sample * weight)
        .collect();
    // `np.fft.rfft` rejects an empty frame; the live frame is never empty.
    let power: Vec<f64> = fft::rfft(&windowed, windowed.len())
        .ok()?
        .iter()
        .map(|bin| {
            let magnitude = libm::hypot(bin.re, bin.im);
            magnitude * magnitude
        })
        .collect();
    let freqs = rfftfreq(frame.len(), 1.0 / sample_rate_hz);
    if !power.iter().any(|&bin| bin > 0.0) || !power.iter().all(|bin| bin.is_finite()) {
        return None;
    }
    Some((freqs, power))
}

/// The bins with `low_hz <= freq <= high_hz`, in order.
fn band(freqs: &[f64], values: &[f64], low_hz: f64, high_hz: f64) -> Vec<f64> {
    freqs
        .iter()
        .zip(values)
        .filter(|&(&freq, _)| freq >= low_hz && freq <= high_hz)
        .map(|(_, &value)| value)
        .collect()
}

fn band_power(freqs: &[f64], power: &[f64], low_hz: f64, high_hz: f64) -> f64 {
    sum(&band(freqs, power, low_hz, high_hz))
}

fn band_flatness(freqs: &[f64], power: &[f64]) -> f64 {
    let band = band(freqs, power, MOMENT_BAND_LOW_HZ, MOMENT_BAND_HIGH_HZ);
    if band.iter().any(|&bin| bin <= 0.0) {
        return 0.0;
    }
    let logs: Vec<f64> = band.iter().map(|&bin| libm::log(bin)).collect();
    libm::exp(mean(&logs)) / mean(&band)
}

/// `sibilant_spectral_moments`: center of gravity, spread, skewness and kurtosis of the
/// power between `low_hz` and `high_hz`.
pub fn sibilant_spectral_moments(
    freqs: &[f64],
    power: &[f64],
    low_hz: f64,
    high_hz: f64,
) -> Option<(f64, f64, f64, f64)> {
    let band_power = band(freqs, power, low_hz, high_hz);
    if band_power.is_empty() {
        return None;
    }
    let total = sum(&band_power);
    if total <= 0.0 || !total.is_finite() {
        return None;
    }
    let band_freqs = band(freqs, freqs, low_hz, high_hz);
    let weighted = |terms: &dyn Fn(f64) -> f64| -> f64 {
        let products: Vec<f64> = band_freqs
            .iter()
            .zip(&band_power)
            .map(|(&freq, &bin)| terms(freq) * bin)
            .collect();
        sum(&products) / total
    };
    let cog = weighted(&|freq| freq);
    if !cog.is_finite() {
        return None;
    }
    let variance = weighted(&|freq| {
        let centered = freq - cog;
        centered * centered
    });
    if variance <= 0.0 || !variance.is_finite() {
        return None;
    }
    let spread = variance.sqrt();
    let skewness = weighted(&|freq| libm::pow((freq - cog) / spread, 3.0));
    let kurtosis = weighted(&|freq| libm::pow((freq - cog) / spread, 4.0));
    if !(spread.is_finite() && skewness.is_finite() && kurtosis.is_finite()) {
        return None;
    }
    Some((cog, spread, skewness, kurtosis))
}

/// Build the reusable spectral view for one candidate frame.
pub fn build_sibilant_frame_view(
    frame: &[f64],
    sample_rate_hz: f64,
    start_time_s: f64,
) -> Option<SibilantFrameSpectralView> {
    let nyquist_hz = sample_rate_hz / 2.0;
    let high_band_high_hz = HIGH_BAND_HIGH_HZ.min(nyquist_hz);
    let moment_band_high_hz = MOMENT_BAND_HIGH_HZ.min(nyquist_hz);
    if high_band_high_hz <= HIGH_BAND_LOW_HZ || moment_band_high_hz <= MOMENT_BAND_LOW_HZ {
        return None;
    }
    let (freqs, power) = sibilant_frame_frequency_view(frame, sample_rate_hz)?;
    // The reference's `not x > 0`, which rejects NaN as well.
    let high_power = band_power(&freqs, &power, HIGH_BAND_LOW_HZ, high_band_high_hz);
    if high_power.is_nan() || high_power <= 0.0 {
        return None;
    }
    let total_power = band_power(&freqs, &power, 0.0, nyquist_hz);
    if total_power.is_nan() || total_power <= 0.0 {
        return None;
    }
    let duration_s = frame.len() as f64 / sample_rate_hz;
    Some(SibilantFrameSpectralView {
        start_time: start_time_s,
        end_time: start_time_s + duration_s,
        center_time: start_time_s + duration_s / 2.0,
        freqs,
        power,
        high_power,
        total_power,
        zero_crossing_rate: zero_crossing_rate(frame, sample_rate_hz),
    })
}

/// Apply the heuristic candidate decision to one frame spectral view, with the live
/// path's empty `voiced_times`.
pub fn decide_sibilant_candidate_frame(
    view: &SibilantFrameSpectralView,
    peak_high_power: f64,
) -> Option<SibilantCandidateFrame> {
    if peak_high_power <= 0.0 {
        return None;
    }
    let high_ratio = view.high_power / view.total_power;
    let high_db_relative = 10.0 * libm::log10(view.high_power / peak_high_power);
    let (cog, spread, skewness, kurtosis) = sibilant_spectral_moments(
        &view.freqs,
        &view.power,
        MOMENT_BAND_LOW_HZ,
        MOMENT_BAND_HIGH_HZ,
    )?;
    if high_ratio < MIN_HIGH_BAND_RATIO
        || band_flatness(&view.freqs, &view.power) > MAX_MOMENT_BAND_FLATNESS
        || high_db_relative < MIN_RELATIVE_HIGH_BAND_DB
        || view.zero_crossing_rate < MIN_ZERO_CROSSING_RATE
    {
        return None;
    }
    Some(SibilantCandidateFrame {
        start_time: view.start_time,
        end_time: view.end_time,
        center_time: view.center_time,
        center_of_gravity_hz: cog,
        spread_hz: spread,
        skewness,
        kurtosis,
        high_band_ratio: high_ratio,
        high_band_db_relative: high_db_relative,
        zero_crossing_rate: view.zero_crossing_rate,
    })
}

/// `merge_sibilant_candidate_frames`: frames in start order (a stable sort, as Python's
/// `sorted`), grouped across gaps of at most `MAX_SEGMENT_GAP_S`.
fn merge_sibilant_candidate_frames(
    frames: &[SibilantCandidateFrame],
) -> Vec<Vec<SibilantCandidateFrame>> {
    let mut ordered = frames.to_vec();
    ordered.sort_by(|a, b| a.start_time.total_cmp(&b.start_time));
    let mut groups: Vec<Vec<SibilantCandidateFrame>> = Vec::new();
    for frame in ordered {
        match groups.last_mut() {
            Some(group)
                if frame.start_time - group[group.len() - 1].end_time
                    <= MAX_SEGMENT_GAP_S + 1e-9 =>
            {
                group.push(frame);
            }
            _ => groups.push(vec![frame]),
        }
    }
    groups
}

/// Form accepted sibilant segments from candidate frames.
pub fn form_sibilant_segments(frames: &[SibilantCandidateFrame]) -> Vec<SibilantSegment> {
    merge_sibilant_candidate_frames(frames)
        .into_iter()
        .filter_map(|group| {
            let start_time = group[0].start_time;
            let end_time = group[group.len() - 1].end_time;
            if end_time - start_time < MIN_SEGMENT_DURATION_S {
                return None;
            }
            let cogs: Vec<f64> = group
                .iter()
                .map(|frame| frame.center_of_gravity_hz)
                .collect();
            if median(&cogs) < MIN_SIBILANT_COG_HZ {
                return None;
            }
            Some(SibilantSegment {
                start_time,
                end_time,
                frames: group,
            })
        })
        .collect()
}

/// `np.median` over the segments of each segment's median of `field`.
fn median_of_medians(
    segments: &[SibilantSegment],
    field: fn(&SibilantCandidateFrame) -> f64,
) -> f64 {
    let medians: Vec<f64> = segments
        .iter()
        .map(|segment| median(&segment.frames.iter().map(field).collect::<Vec<f64>>()))
        .collect();
    median(&medians)
}

/// The median over segments of each segment's median center of gravity, spread, skewness
/// and kurtosis.
fn segment_moment_medians(segments: &[SibilantSegment]) -> [f64; 4] {
    [
        median_of_medians(segments, |frame| frame.center_of_gravity_hz),
        median_of_medians(segments, |frame| frame.spread_hz),
        median_of_medians(segments, |frame| frame.skewness),
        median_of_medians(segments, |frame| frame.kurtosis),
    ]
}

/// Aggregate per-segment spectral moments into a `SibilantResult`.
pub fn aggregate_sibilant_segments(
    segments: &[SibilantSegment],
    method: &'static str,
) -> Option<SibilantResult> {
    aggregate_sibilant_segments_unrounded(segments, method).map(SibilantResult::rounded)
}

/// `aggregate_sibilant_segments` before the rounding of its moments and total duration.
pub fn aggregate_sibilant_segments_unrounded(
    segments: &[SibilantSegment],
    method: &'static str,
) -> Option<SibilantResult> {
    if segments.is_empty() {
        return None;
    }
    let [center_of_gravity_hz, spread_hz, skewness, kurtosis] = segment_moment_medians(segments);
    // Python's builtin `sum` before 3.12: sequential from 0. From 3.12 it is compensated;
    // the parity bound covers both orders.
    let mut total_duration_s = 0.0;
    for segment in segments {
        total_duration_s += segment.duration();
    }
    if ![
        center_of_gravity_hz,
        spread_hz,
        skewness,
        kurtosis,
        total_duration_s,
    ]
    .iter()
    .all(|value| value.is_finite())
    {
        return None;
    }
    Some(SibilantResult {
        center_of_gravity_hz,
        spread_hz,
        skewness,
        kurtosis,
        segment_count: segments.len(),
        total_duration_s,
        method,
    })
}
