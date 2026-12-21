//! Live voice-quality proxy metrics for realtime previews.
//!
//! Samples are float64. The mean, the mean square and the band sums are pairwise sums
//! in NumPy's order; the spectrum is `vocal_core::fft`, `log2` and `log10` come from
//! `libm`, and the slope is `polyfit_linear`, so the proxies agree to rounding with the
//! NumPy computation the committed reference packets were recorded from
//! (`tests/fixtures/rust_core/`).

use crate::InvalidArgument;
use crate::fft;
use crate::numeric::{hanning, mean, polyfit_linear, rfftfreq, sum};
use crate::pitch::{PitchOptions, estimate_f0};
use crate::rounding::python_round;

pub const MIN_QUALITY_WINDOW_S: f64 = 0.080;
pub const DEFAULT_PERIODICITY_FLOOR: f64 = 0.25;
pub const BRIGHTNESS_SPLIT_HZ: f64 = 2_000.0;

const PREVIEW_REASONS: &[&str] = &["live_preview", "experimental"];

/// Live voice-quality proxy values, not final voice-quality fields; the fields are
/// `RealtimeQualityEstimate.to_dict`'s keys.
///
/// `estimate_live_quality_unrounded` returns the values before the reference's
/// `round(x, 3)`; `rounded` applies it, the only place it happens.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct RealtimeQualityEstimate {
    pub confidence: &'static str,
    pub reasons: &'static [&'static str],
    pub periodicity: Option<f64>,
    pub brightness: Option<f64>,
    pub spectral_slope_db_per_octave: Option<f64>,
}

impl RealtimeQualityEstimate {
    fn unavailable(reason: &'static [&'static str]) -> Self {
        Self {
            confidence: "unavailable",
            reasons: reason,
            periodicity: None,
            brightness: None,
            spectral_slope_db_per_octave: None,
        }
    }

    /// The published estimate: each value rounded to three decimals.
    pub fn rounded(self) -> Self {
        let round = |value| python_round(value, 3);
        Self {
            periodicity: self.periodicity.map(round),
            brightness: self.brightness.map(round),
            spectral_slope_db_per_octave: self.spectral_slope_db_per_octave.map(round),
            ..self
        }
    }
}

const WARMING_UP: &[&str] = &["warming_up"];
const INSUFFICIENT_SIGNAL: &[&str] = &["insufficient_signal"];
const LOW_SNR: &[&str] = &["low_snr"];

/// Validate the live quality settings before reading any samples.
///
/// # Errors
/// The sample rate and window must be positive, the window finite, and the
/// periodicity floor in the inclusive range 0 to 1.
pub fn validate_quality_arguments(
    sample_rate_hz: u32,
    min_window_s: f64,
    periodicity_floor: f64,
) -> Result<(), InvalidArgument> {
    if sample_rate_hz == 0 {
        return Err(InvalidArgument("sample_rate_hz must be positive"));
    }
    if !min_window_s.is_finite() || min_window_s <= 0.0 {
        return Err(InvalidArgument("min_window_s must be finite and positive"));
    }
    if !periodicity_floor.is_finite() || !(0.0..=1.0).contains(&periodicity_floor) {
        return Err(InvalidArgument(
            "periodicity_floor must be between 0.0 and 1.0",
        ));
    }
    Ok(())
}

/// Return live proxy values rounded to three decimals.
///
/// # Errors
/// Propagates the input and analysis errors of [`estimate_live_quality_unrounded`].
pub fn estimate_live_quality(
    samples: &[f64],
    sample_rate_hz: u32,
    min_window_s: f64,
    periodicity_floor: f64,
) -> Result<RealtimeQualityEstimate, InvalidArgument> {
    estimate_live_quality_unrounded(samples, sample_rate_hz, min_window_s, periodicity_floor)
        .map(RealtimeQualityEstimate::rounded)
}

/// Return unrounded proxies. Short or weak signals produce an unavailable estimate.
///
/// # Errors
/// Rejects nonfinite samples and settings that fail [`validate_quality_arguments`].
/// Propagates errors from pitch estimation, the FFT and the spectral slope fit.
pub fn estimate_live_quality_unrounded(
    samples: &[f64],
    sample_rate_hz: u32,
    min_window_s: f64,
    periodicity_floor: f64,
) -> Result<RealtimeQualityEstimate, InvalidArgument> {
    validate_quality_arguments(sample_rate_hz, min_window_s, periodicity_floor)?;
    if !samples.iter().all(|sample| sample.is_finite()) {
        return Err(InvalidArgument("samples must be finite"));
    }
    let rate = f64::from(sample_rate_hz);
    if samples.len() as f64 / rate < min_window_s {
        return Ok(RealtimeQualityEstimate::unavailable(WARMING_UP));
    }

    let center = mean(samples);
    let centered: Vec<f64> = samples.iter().map(|sample| sample - center).collect();
    let squares: Vec<f64> = centered.iter().map(|sample| sample * sample).collect();
    let rms = mean(&squares).sqrt();
    if rms <= 1e-4 {
        return Ok(RealtimeQualityEstimate::unavailable(INSUFFICIENT_SIGNAL));
    }

    let options = PitchOptions {
        min_confidence: 0.0,
        ..PitchOptions::default()
    };
    let periodicity = estimate_f0(&centered, sample_rate_hz, &options)?.confidence;
    if periodicity < periodicity_floor {
        return Ok(RealtimeQualityEstimate::unavailable(LOW_SNR));
    }

    let (Some(brightness), Some(slope)) = spectral_proxies(&centered, rate)? else {
        return Ok(RealtimeQualityEstimate::unavailable(INSUFFICIENT_SIGNAL));
    };
    Ok(RealtimeQualityEstimate {
        confidence: if periodicity >= 0.60 {
            "moderate"
        } else {
            "low"
        },
        reasons: PREVIEW_REASONS,
        periodicity: Some(periodicity),
        brightness: Some(brightness),
        spectral_slope_db_per_octave: Some(slope),
    })
}

/// The share of power at or above 2 kHz and the least-squares slope
/// of power in dB against log2 frequency, over the finite, positive bins above 80 Hz.
fn spectral_proxies(
    samples: &[f64],
    rate: f64,
) -> Result<(Option<f64>, Option<f64>), InvalidArgument> {
    let window = hanning(samples.len());
    let windowed: Vec<f64> = samples
        .iter()
        .zip(&window)
        .map(|(sample, weight)| sample * weight)
        .collect();
    let power: Vec<f64> = fft::rfft(&windowed, windowed.len())?
        .iter()
        .map(|bin| {
            let magnitude = libm::hypot(bin.re, bin.im);
            magnitude * magnitude
        })
        .collect();
    let freqs = rfftfreq(windowed.len(), 1.0 / rate);
    let valid: Vec<(f64, f64)> = freqs
        .iter()
        .zip(&power)
        .filter(|&(&freq, &bin)| freq > 80.0 && bin.is_finite() && bin > 0.0)
        .map(|(&freq, &bin)| (freq, bin))
        .collect();
    if valid.is_empty() {
        return Ok((None, None));
    }
    let valid_power: Vec<f64> = valid.iter().map(|&(_, bin)| bin).collect();
    let total_power = sum(&valid_power);
    if total_power <= 0.0 || !total_power.is_finite() {
        return Ok((None, None));
    }
    let bright: Vec<f64> = valid
        .iter()
        .filter(|&&(freq, _)| freq >= BRIGHTNESS_SPLIT_HZ)
        .map(|&(_, bin)| bin)
        .collect();
    let brightness = sum(&bright) / total_power;

    if valid.len() < 2 {
        return Ok((Some(brightness), None));
    }
    let log_freqs: Vec<f64> = valid.iter().map(|&(freq, _)| libm::log2(freq)).collect();
    let power_db: Vec<f64> = valid_power
        .iter()
        .map(|&bin| 10.0 * libm::log10(bin))
        .collect();
    let (slope, _intercept) = polyfit_linear(&log_freqs, &power_db)?;
    if !slope.is_finite() {
        return Ok((Some(brightness), None));
    }
    Ok((Some(brightness), Some(slope)))
}
