//! Preview F0 and voicing from FFT-based normalized autocorrelation.
//!
//! Port of `src/vocal_analyzer/realtime/pitch.py`, which documents the continuity prior,
//! the lower-octave check and every threshold. Samples are float64 (the reference casts
//! its input with `np.asarray(samples, dtype=np.float64)`). The mean, the mean square and
//! the band sums are NumPy's pairwise sums; `np.dot` goes through BLAS in the reference
//! and is a sequential sum here, and the FFTs are `vocal_core::fft`, so the
//! autocorrelation and the spectra agree with NumPy to rounding.

use crate::InvalidArgument;
use crate::fft::{self, Complex};
use crate::numeric::{hanning, mean, median, rfftfreq, sum};
use crate::rounding::{python_round, round_to_int};

/// The reason code every estimate carries (`PITCH_PREVIEW_SOURCE`).
pub const PITCH_PREVIEW_SOURCE: &str = "live_preview";
pub const CONTINUITY_LAG_WINDOW: f64 = 0.25;
pub const CONTINUITY_PREFERENCE: f64 = 0.75;
pub const LOWER_OCTAVE_MIN_ODD_POWER_FRACTION: f64 = 1e-3;
pub const LOWER_OCTAVE_MIN_FUNDAMENTAL_PROMINENCE: f64 = 20.0;
pub const LOWER_OCTAVE_MAX_HARMONIC: usize = 8;
pub const FRAME_PERIODICITY_VOICED_THRESHOLD: f64 = 0.25;

pub const DEFAULT_PITCH_FLOOR_HZ: f64 = 75.0;
pub const DEFAULT_PITCH_CEILING_HZ: f64 = 600.0;
pub const DEFAULT_MIN_CONFIDENCE: f64 = 0.30;
pub const DEFAULT_MIN_RMS: f64 = 1e-4;

/// Preview F0 estimate from a short backend analysis window.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct PitchEstimate {
    pub f0_hz: Option<f64>,
    pub confidence: f64,
    pub voiced: bool,
    pub window_duration_s: f64,
    pub source: &'static str,
    pub prior_override: bool,
}

impl PitchEstimate {
    fn unvoiced(confidence: f64, window_duration_s: f64, prior_override: bool) -> Self {
        Self {
            f0_hz: None,
            confidence,
            voiced: false,
            window_duration_s,
            source: PITCH_PREVIEW_SOURCE,
            prior_override,
        }
    }
}

/// The keyword arguments of `estimate_f0`, with the reference's defaults.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct PitchOptions {
    pub pitch_floor_hz: f64,
    pub pitch_ceiling_hz: f64,
    pub min_confidence: f64,
    pub min_rms: f64,
    pub previous_f0_hz: Option<f64>,
}

impl Default for PitchOptions {
    fn default() -> Self {
        Self {
            pitch_floor_hz: DEFAULT_PITCH_FLOOR_HZ,
            pitch_ceiling_hz: DEFAULT_PITCH_CEILING_HZ,
            min_confidence: DEFAULT_MIN_CONFIDENCE,
            min_rms: DEFAULT_MIN_RMS,
            previous_f0_hz: None,
        }
    }
}

fn require_finite(value: f64, error: &'static str) -> Result<(), InvalidArgument> {
    if value.is_finite() {
        Ok(())
    } else {
        Err(InvalidArgument(error))
    }
}

/// The reference's checks on the scalar arguments, in its order; they run before any
/// sample is read.
pub fn validate_pitch_options(
    sample_rate_hz: u32,
    options: &PitchOptions,
) -> Result<(), InvalidArgument> {
    if sample_rate_hz == 0 {
        return Err(InvalidArgument("sample_rate_hz must be positive"));
    }
    let floor = options.pitch_floor_hz;
    let ceiling = options.pitch_ceiling_hz;
    require_finite(floor, "pitch_floor_hz must be finite")?;
    require_finite(ceiling, "pitch_ceiling_hz must be finite")?;
    require_finite(options.min_confidence, "min_confidence must be finite")?;
    require_finite(options.min_rms, "min_rms must be finite")?;
    if floor <= 0.0 || ceiling <= 0.0 {
        return Err(InvalidArgument("pitch bounds must be positive"));
    }
    if floor >= ceiling {
        return Err(InvalidArgument(
            "pitch_floor_hz must be lower than pitch_ceiling_hz",
        ));
    }
    if !(0.0..=1.0).contains(&options.min_confidence) {
        return Err(InvalidArgument("min_confidence must be between 0 and 1"));
    }
    if options.min_rms < 0.0 {
        return Err(InvalidArgument("min_rms must be non-negative"));
    }
    Ok(())
}

/// Python's `min(1.0, max(0.0, value))`, with a non-finite value read as 0.
fn clamp_confidence(value: f64) -> f64 {
    if !value.is_finite() {
        return 0.0;
    }
    let low = if value > 0.0 { value } else { 0.0 };
    if low < 1.0 { low } else { 1.0 }
}

/// `x - float(np.mean(x))`.
fn centered(samples: &[f64]) -> Vec<f64> {
    let centre = mean(samples);
    samples.iter().map(|sample| sample - centre).collect()
}

/// `x * np.hanning(len(x))`.
fn hann_windowed(samples: &[f64]) -> Vec<f64> {
    samples
        .iter()
        .zip(hanning(samples.len()))
        .map(|(sample, weight)| sample * weight)
        .collect()
}

/// The non-negative lags of the autocorrelation, through a zero-padded power spectrum.
fn autocorrelate_nonnegative(samples: &[f64]) -> Vec<f64> {
    let length = samples.len();
    let bits = usize::BITS - (2 * length - 1).leading_zeros();
    let fft_size = 1usize << bits;
    let spectrum = fft::rfft(samples, fft_size).expect("the FFT size is positive");
    let power: Vec<Complex> = spectrum.iter().map(|&bin| bin * bin.conj()).collect();
    let mut autocorr = fft::irfft(&power, fft_size).expect("the FFT size is positive");
    autocorr.truncate(length);
    autocorr
}

/// Indices `i` in `lo..=hi` where `values[i]` is at least both neighbours, ascending.
fn local_maxima(values: &[f64], lo: usize, hi: usize) -> Vec<usize> {
    (lo..=hi)
        .filter(|&index| values[index] >= values[index - 1] && values[index] >= values[index + 1])
        .collect()
}

/// The first index of the largest value among `indices` (`np.argmax`).
fn first_max(values: &[f64], indices: &[usize]) -> usize {
    let mut best = indices[0];
    for &index in &indices[1..] {
        if values[index] > values[best] {
            best = index;
        }
    }
    best
}

/// Normalized autocorrelation of `frame` at the period of `f0_hz`, or 0 when the frame is
/// no longer than one period.
pub fn frame_periodicity_at(
    frame: &[f64],
    sample_rate_hz: u32,
    f0_hz: f64,
) -> Result<f64, InvalidArgument> {
    if f0_hz == 0.0 {
        return Err(InvalidArgument("float division by zero"));
    }
    let lag = round_to_int(f64::from(sample_rate_hz) / f0_hz)?;
    if lag <= 0 || lag >= frame.len() as i64 {
        return Ok(0.0);
    }
    let lag = lag as usize;
    let (head, tail) = (&frame[..frame.len() - lag], &frame[lag..]);
    let denominator = (dot(head, head) * dot(tail, tail)).sqrt();
    if denominator <= 0.0 {
        return Ok(0.0);
    }
    Ok(dot(head, tail) / denominator)
}

/// `np.dot` as a sequential sum; BLAS orders it otherwise, so the two agree to rounding.
fn dot(left: &[f64], right: &[f64]) -> f64 {
    let mut total = 0.0;
    for (a, b) in left.iter().zip(right) {
        total += a * b;
    }
    total
}

/// Whether odd-harmonic energy supports `lower_f0_hz` as the fundamental.
pub fn has_lower_octave_spectral_support(
    samples: &[f64],
    sample_rate_hz: u32,
    lower_f0_hz: f64,
) -> bool {
    if samples.len() < 3 {
        return false;
    }
    let length = samples.len();
    let spectrum = fft::rfft(&hann_windowed(&centered(samples)), length)
        .expect("the window holds at least three samples");
    let power: Vec<f64> = spectrum
        .iter()
        .map(|bin| {
            let magnitude = libm::hypot(bin.re, bin.im);
            magnitude * magnitude
        })
        .collect();
    if !power[1..].iter().any(|&value| value > 0.0) {
        return false;
    }
    let rate = f64::from(sample_rate_hz);
    let frequencies = rfftfreq(length, 1.0 / rate);
    let bin_width_hz = rate / length as f64;
    let wide = 1.5 * bin_width_hz;
    let relative = 0.04 * lower_f0_hz;
    let band_half_width_hz = if relative > wide { relative } else { wide };
    let noise_power = median(&power[1..]);
    let in_band = |frequency: f64, centre: f64| (frequency - centre).abs() <= band_half_width_hz;

    let harmonic_power: Vec<f64> = (1..=LOWER_OCTAVE_MAX_HARMONIC)
        .map(|harmonic| {
            let centre = harmonic as f64 * lower_f0_hz;
            let band: Vec<f64> = frequencies
                .iter()
                .zip(&power)
                .filter(|&(&frequency, _)| in_band(frequency, centre))
                .map(|(_, &value)| value)
                .collect();
            sum(&band)
        })
        .collect();

    // Python's builtin sum before 3.12: sequential from the integer 0. From 3.12 it is
    // compensated; the parity bound covers both orders.
    let total_power = harmonic_power
        .iter()
        .fold(0.0, |total, value| total + value);
    if total_power <= 0.0 {
        return false;
    }
    let odd_power = harmonic_power
        .iter()
        .step_by(2)
        .fold(0.0, |total, value| total + value);
    let odd_fraction = odd_power / total_power;
    let fundamental_bins = frequencies
        .iter()
        .filter(|&&frequency| in_band(frequency, lower_f0_hz))
        .count();
    let noise = noise_power * fundamental_bins as f64;
    let fundamental_prominence = harmonic_power[0]
        / if noise > f64::MIN_POSITIVE {
            noise
        } else {
            f64::MIN_POSITIVE
        };
    odd_fraction >= LOWER_OCTAVE_MIN_ODD_POWER_FRACTION
        && fundamental_prominence >= LOWER_OCTAVE_MIN_FUNDAMENTAL_PROMINENCE
}

struct LagRange {
    min_lag: usize,
    max_lag: usize,
    min_confidence: f64,
}

/// The strongest local maximum near `prior_lag` when it nearly ties the global maximum at
/// `lag_index`; otherwise `lag_index`.
fn prefer_prior_lag(
    normalized: &[f64],
    lag_index: usize,
    prior_lag: f64,
    range: &LagRange,
) -> usize {
    // int(np.floor(...)) of a positive finite lag; `as` saturates where Python would
    // raise, which no published prior reaches.
    let lo_bound = libm::floor(prior_lag * (1.0 - CONTINUITY_LAG_WINDOW)) as i64;
    let hi_bound = libm::ceil(prior_lag * (1.0 + CONTINUITY_LAG_WINDOW)) as i64;
    let lo = lo_bound.max(range.min_lag as i64);
    let hi = hi_bound.min(range.max_lag as i64);
    if lo > hi || (lo..=hi).contains(&(lag_index as i64)) {
        return lag_index;
    }
    let peaks = local_maxima(normalized, lo as usize, hi as usize);
    if peaks.is_empty() {
        return lag_index;
    }
    let prior_index = first_max(normalized, &peaks);
    let prior_value = normalized[prior_index];
    if prior_value < range.min_confidence {
        return lag_index;
    }
    if prior_value >= CONTINUITY_PREFERENCE * normalized[lag_index] {
        return prior_index;
    }
    lag_index
}

/// Estimate preview F0 with FFT-based normalized autocorrelation; `previous_f0_hz` in
/// `options` engages the octave-flip continuity prior.
pub fn estimate_f0(
    samples: &[f64],
    sample_rate_hz: u32,
    options: &PitchOptions,
) -> Result<PitchEstimate, InvalidArgument> {
    let estimate = estimate_f0_unrounded(samples, sample_rate_hz, options)?;
    Ok(PitchEstimate {
        f0_hz: estimate.f0_hz.map(|f0_hz| python_round(f0_hz, 2)),
        ..estimate
    })
}

/// `estimate_f0` with `f0_hz` before the reference's `round(f0_hz, 2)`.
pub fn estimate_f0_unrounded(
    samples: &[f64],
    sample_rate_hz: u32,
    options: &PitchOptions,
) -> Result<PitchEstimate, InvalidArgument> {
    validate_pitch_options(sample_rate_hz, options)?;
    if !samples.iter().all(|sample| sample.is_finite()) {
        return Err(InvalidArgument("samples must be finite"));
    }
    let rate = f64::from(sample_rate_hz);
    let window_duration_s = samples.len() as f64 / rate;
    let unvoiced = PitchEstimate::unvoiced(0.0, window_duration_s, false);
    if samples.len() < 3 {
        return Ok(unvoiced);
    }
    let mono = centered(samples);
    let squares: Vec<f64> = mono.iter().map(|sample| sample * sample).collect();
    let rms = mean(&squares).sqrt();
    if rms <= options.min_rms {
        return Ok(unvoiced);
    }

    let min_lag = (libm::floor(rate / options.pitch_ceiling_hz) as i64).max(1);
    let max_lag = (libm::ceil(rate / options.pitch_floor_hz) as i64).min(mono.len() as i64 - 2);
    if max_lag <= min_lag {
        return Ok(unvoiced);
    }
    let (min_lag, max_lag) = (min_lag as usize, max_lag as usize);

    let autocorr = autocorrelate_nonnegative(&hann_windowed(&mono));
    let energy = autocorr[0];
    if energy <= 0.0 || !energy.is_finite() {
        return Ok(unvoiced);
    }
    let normalized: Vec<f64> = autocorr.iter().map(|value| value / energy).collect();

    let peaks = local_maxima(&normalized, min_lag, max_lag);
    if peaks.is_empty() {
        return Ok(unvoiced);
    }
    let mut lag_index = first_max(&normalized, &peaks);
    if min_lag >= 2 {
        let shorter = local_maxima(&normalized, 1, min_lag - 1);
        if !shorter.is_empty() {
            let strongest = normalized[first_max(&normalized, &shorter)];
            let at_lag = normalized[lag_index];
            let threshold = if at_lag > 0.8 { at_lag } else { 0.8 };
            if strongest > threshold {
                return Ok(unvoiced);
            }
        }
    }

    let mut prior_override = false;
    if let Some(previous) = options.previous_f0_hz
        && previous.is_finite()
        && previous > 0.0
    {
        let range = LagRange {
            min_lag,
            max_lag,
            min_confidence: options.min_confidence,
        };
        let preferred = prefer_prior_lag(&normalized, lag_index, rate / previous, &range);
        prior_override = preferred != lag_index;
        lag_index = preferred;
    }
    let confidence = clamp_confidence(normalized[lag_index]);
    let mut lag_estimate = lag_index as f64;
    if 1 <= lag_index && lag_index < normalized.len() - 1 {
        let (before, at, after) = (
            normalized[lag_index - 1],
            normalized[lag_index],
            normalized[lag_index + 1],
        );
        let denominator = before - 2.0 * at + after;
        if denominator.abs() > 1e-12 {
            lag_estimate += 0.5 * (before - after) / denominator;
        }
    }

    if confidence < options.min_confidence {
        return Ok(PitchEstimate::unvoiced(
            confidence,
            window_duration_s,
            prior_override,
        ));
    }
    let f0_hz = rate / lag_estimate;
    if !(options.pitch_floor_hz <= f0_hz && f0_hz <= options.pitch_ceiling_hz) {
        return Ok(PitchEstimate::unvoiced(
            confidence,
            window_duration_s,
            prior_override,
        ));
    }
    Ok(PitchEstimate {
        f0_hz: Some(f0_hz),
        confidence,
        voiced: true,
        window_duration_s,
        source: PITCH_PREVIEW_SOURCE,
        prior_override,
    })
}
