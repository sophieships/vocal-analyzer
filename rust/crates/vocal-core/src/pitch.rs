//! Preview F0 and voicing from FFT-based normalized autocorrelation.
//!
//! The continuity prior, the lower-octave check and every threshold are those of the
//! NumPy computation the committed reference packets were recorded from
//! (`tests/fixtures/rust_core/`). Samples are float64. The mean, the mean square and the
//! band sums are pairwise sums in NumPy's order; dot products, which NumPy hands to
//! BLAS, are sequential sums here, and the FFTs are `vocal_core::fft`, so the
//! autocorrelation and the spectra agree with NumPy's to rounding.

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
///
/// # Errors
/// Rejects a zero sample rate, nonpositive or unordered pitch bounds,
/// confidence outside 0..=1, negative minimum RMS or non-finite thresholds.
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
    let center = mean(samples);
    samples.iter().map(|sample| sample - center).collect()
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
fn autocorrelate_nonnegative(samples: &[f64]) -> Result<Vec<f64>, InvalidArgument> {
    let fft_size = samples
        .len()
        .checked_mul(2)
        .and_then(usize::checked_next_power_of_two)
        .ok_or(InvalidArgument("pitch transform length overflow"))?;
    let spectrum = fft::rfft(samples, fft_size)?;
    let power: Vec<Complex> = spectrum.iter().map(|&bin| bin * bin.conj()).collect();
    let mut autocorr = fft::irfft(&power, fft_size)?;
    autocorr.truncate(samples.len());
    Ok(autocorr)
}

#[derive(Clone, Copy)]
struct LagPeak<'a> {
    lag: usize,
    neighbors: &'a [f64; 3],
}

impl LagPeak<'_> {
    fn height(self) -> f64 {
        self.neighbors[1]
    }

    fn interpolated_lag(self) -> f64 {
        let &[before, at, after] = self.neighbors;
        let denominator = before - 2.0 * at + after;
        let lag = self.lag as f64;
        if denominator.abs() > 1e-12 {
            lag + 0.5 * (before - after) / denominator
        } else {
            lag
        }
    }
}

/// Search positive lags in ascending order. Equal maxima keep the first lag.
fn strongest_peak(values: &[f64], lo: usize, hi: usize) -> Option<LagPeak<'_>> {
    let window = values.get(lo.checked_sub(1)?..=hi.checked_add(1)?)?;
    let mut best: Option<LagPeak> = None;
    for (offset, neighbors) in window.array_windows::<3>().enumerate() {
        let &[left, at, right] = neighbors;
        if at >= left && at >= right && best.is_none_or(|peak| at > peak.height()) {
            best = Some(LagPeak {
                lag: lo + offset,
                neighbors,
            });
        }
    }
    best
}

/// Normalized autocorrelation of `frame` at the period of `f0_hz`, or 0 when the frame is
/// no longer than one period.
///
/// # Errors
/// Rejects zero frequency and periods that cannot be rounded to a signed
/// 64-bit sample count.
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
    let (head, _) = frame.split_at(frame.len() - lag);
    let (_, tail) = frame.split_at(lag);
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
    let Ok(spectrum) = fft::rfft(&hann_windowed(&centered(samples)), length) else {
        return false;
    };
    let power: Vec<f64> = spectrum
        .iter()
        .map(|bin| {
            let magnitude = libm::hypot(bin.re, bin.im);
            magnitude * magnitude
        })
        .collect();
    let Some((_, non_dc)) = power.split_first() else {
        return false;
    };
    if !non_dc.iter().any(|&value| value > 0.0) {
        return false;
    }
    let rate = f64::from(sample_rate_hz);
    let frequencies = rfftfreq(length, 1.0 / rate);
    let bin_width_hz = rate / length as f64;
    let wide = 1.5 * bin_width_hz;
    let relative = 0.04 * lower_f0_hz;
    let band_half_width_hz = if relative > wide { relative } else { wide };
    let noise_power = median(non_dc);
    let in_band = |frequency: f64, center: f64| (frequency - center).abs() <= band_half_width_hz;

    let harmonic_power: [f64; LOWER_OCTAVE_MAX_HARMONIC] = std::array::from_fn(|index| {
        let center = (index + 1) as f64 * lower_f0_hz;
        let band: Vec<f64> = frequencies
            .iter()
            .zip(&power)
            .filter(|&(&frequency, _)| in_band(frequency, center))
            .map(|(_, &value)| value)
            .collect();
        sum(&band)
    });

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
/// `best`; otherwise `best`.
fn prefer_prior_lag<'a>(
    normalized: &'a [f64],
    best: LagPeak<'a>,
    prior_lag: f64,
    range: &LagRange,
) -> LagPeak<'a> {
    // int(np.floor(...)) of a positive finite lag; `as` saturates where Python would
    // raise, which no published prior reaches.
    let lo_bound = libm::floor(prior_lag * (1.0 - CONTINUITY_LAG_WINDOW)) as i64;
    let hi_bound = libm::ceil(prior_lag * (1.0 + CONTINUITY_LAG_WINDOW)) as i64;
    let lo = lo_bound.max(range.min_lag as i64);
    let hi = hi_bound.min(range.max_lag as i64);
    if lo > hi || (lo..=hi).contains(&(best.lag as i64)) {
        return best;
    }
    strongest_peak(normalized, lo as usize, hi as usize)
        .filter(|prior| {
            prior.height() >= range.min_confidence
                && prior.height() >= CONTINUITY_PREFERENCE * best.height()
        })
        .unwrap_or(best)
}

/// Estimate preview F0 with FFT-based normalized autocorrelation; `previous_f0_hz` in
/// `options` engages the octave-flip continuity prior.
///
/// # Errors
/// Rejects non-finite samples, invalid settings as in [`validate_pitch_options`],
/// and windows that cannot be transformed by [`fft::rfft`].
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
///
/// # Errors
/// Rejects the same samples and settings as [`estimate_f0`].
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

    let autocorr = autocorrelate_nonnegative(&hann_windowed(&mono))?;
    let &energy = autocorr
        .first()
        .ok_or(InvalidArgument("empty pitch autocorrelation"))?;
    if energy <= 0.0 || !energy.is_finite() {
        return Ok(unvoiced);
    }
    let normalized: Vec<f64> = autocorr.iter().map(|value| value / energy).collect();

    let Some(best) = strongest_peak(&normalized, min_lag, max_lag) else {
        return Ok(unvoiced);
    };
    if min_lag >= 2
        && let Some(shorter) = strongest_peak(&normalized, 1, min_lag - 1)
        && shorter.height() > best.height().max(0.8)
    {
        return Ok(unvoiced);
    }

    let chosen = if let Some(previous) = options.previous_f0_hz
        && previous.is_finite()
        && previous > 0.0
    {
        let range = LagRange {
            min_lag,
            max_lag,
            min_confidence: options.min_confidence,
        };
        prefer_prior_lag(&normalized, best, rate / previous, &range)
    } else {
        best
    };
    let prior_override = chosen.lag != best.lag;
    let confidence = clamp_confidence(chosen.height());
    let lag_estimate = chosen.interpolated_lag();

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
