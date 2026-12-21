//! The live LPC pole fit and the peak filter that names three of its poles F1 to F3.
//!
//! A pole's bandwidth is `B = -fs * ln(r) / pi`, approximately the -3 dB width of a narrow
//! isolated peak. The frame's mean and mean square are pairwise sums in NumPy's order and
//! the window is `np.hamming`'s; the autocorrelation and the Levinson dot products are
//! sequential sums where NumPy calls BLAS, and the roots come from `roots::roots`, so
//! poles agree with the committed reference packets to rounding. The binding's
//! `inspect_frame_formants` and `NARROW_PEAK_FILTER`, built on `frame_candidates`, serve
//! only tests and diagnostics.

use core::f64::consts::PI;

use crate::InvalidArgument;
use crate::fft::Complex;
use crate::numeric::{hamming, mean};
use crate::roots::{autocorrelation, roots};

pub const DEFAULT_FORMANT_CEILING_HZ: f64 = 5_500.0;
pub const MIN_VOICED_CONFIDENCE: f64 = 0.30;
pub const MIN_CANDIDATE_FREQUENCY_HZ: f64 = 90.0;

/// Which LPC poles count as formant candidates; both bandwidth bounds are strict. The
/// binding's filter also has a `name`, which only `inspect_frame_formants` reports.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct PeakFilter {
    pub min_bandwidth_hz: f64,
    pub max_bandwidth_hz: f64,
}

/// The filter behind `live_lpc_f1_f3_v1`.
pub const SHIPPED_PEAK_FILTER: PeakFilter = PeakFilter {
    min_bandwidth_hz: 80.0,
    max_bandwidth_hz: 2_400.0,
};

impl PeakFilter {
    /// # Errors
    /// Both bounds must be finite, with `0 <= min_bandwidth_hz < max_bandwidth_hz`.
    pub fn new(min_bandwidth_hz: f64, max_bandwidth_hz: f64) -> Result<Self, InvalidArgument> {
        if !min_bandwidth_hz.is_finite() || min_bandwidth_hz < 0.0 {
            return Err(InvalidArgument(
                "min_bandwidth_hz must be finite and non-negative",
            ));
        }
        if !max_bandwidth_hz.is_finite() || max_bandwidth_hz <= min_bandwidth_hz {
            return Err(InvalidArgument(
                "max_bandwidth_hz must be finite and above min_bandwidth_hz",
            ));
        }
        Ok(Self {
            min_bandwidth_hz,
            max_bandwidth_hz,
        })
    }

    pub fn verdict(
        &self,
        frequency_hz: f64,
        bandwidth_hz: f64,
        formant_ceiling_hz: f64,
    ) -> &'static str {
        if !(frequency_hz.is_finite() && bandwidth_hz.is_finite()) {
            "non_finite"
        } else if frequency_hz <= MIN_CANDIDATE_FREQUENCY_HZ {
            "below_frequency_floor"
        } else if frequency_hz >= formant_ceiling_hz {
            "above_formant_ceiling"
        } else if bandwidth_hz <= self.min_bandwidth_hz {
            "bandwidth_below_floor"
        } else if bandwidth_hz >= self.max_bandwidth_hz {
            "bandwidth_above_cap"
        } else {
            "accepted"
        }
    }
}

/// One positive-frequency LPC pole and what the peak filter made of it.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct PoleCandidate {
    pub frequency_hz: f64,
    pub bandwidth_hz: f64,
    pub verdict: &'static str,
}

/// What `frame_candidates` returns: the outcome (`"formants"`, `"below_level"`,
/// `"lpc_failed"` or `"too_few_candidates"`), the LPC order used (0 when none ran) and
/// the poles in frequency order.
#[derive(Debug, Clone, PartialEq)]
pub struct FrameCandidates {
    pub outcome: &'static str,
    pub order: usize,
    pub candidates: Vec<PoleCandidate>,
}

impl FrameCandidates {
    fn without_poles(outcome: &'static str, order: usize) -> Self {
        Self {
            outcome,
            order,
            candidates: Vec::new(),
        }
    }
}

/// F1 to F3 of one frame: the first three accepted poles, or `None` without three.
///
/// # Errors
/// Propagates frame and root solver errors from [`frame_candidates`].
pub fn estimate_frame_formants(
    frame: &[f64],
    sample_rate_hz: u32,
    formant_ceiling_hz: f64,
    min_rms: f64,
    peak_filter: &PeakFilter,
) -> Result<Option<[f64; 3]>, InvalidArgument> {
    let frame = frame_candidates(
        frame,
        sample_rate_hz,
        formant_ceiling_hz,
        min_rms,
        peak_filter,
    )?;
    Ok(first_three_accepted(&frame.candidates))
}

/// LPC-fit one frame and judge every positive-frequency pole.
///
/// # Errors
/// Rejects an empty frame and propagates errors from the LPC root solver.
pub fn frame_candidates(
    frame: &[f64],
    sample_rate_hz: u32,
    formant_ceiling_hz: f64,
    min_rms: f64,
    peak_filter: &PeakFilter,
) -> Result<FrameCandidates, InvalidArgument> {
    let (&first, samples) = frame
        .split_first()
        .ok_or(InvalidArgument("frame must not be empty"))?;
    let frame_mean = mean(frame);
    let squares: Vec<f64> = frame
        .iter()
        .map(|sample| {
            let centered = sample - frame_mean;
            centered * centered
        })
        .collect();
    if mean(&squares).sqrt() <= min_rms.max(1e-4) {
        return Ok(FrameCandidates::without_poles("below_level", 0));
    }
    // The first sample has no predecessor. Keep it separate to preserve signed zero.
    let mut windowed = hamming(frame.len());
    let (head, tail) = windowed
        .split_first_mut()
        .ok_or(InvalidArgument("empty Hamming window"))?;
    let mut previous = first - frame_mean;
    *head *= previous;
    for (weight, &sample) in tail.iter_mut().zip(samples) {
        let current = sample - frame_mean;
        *weight *= current - 0.97 * previous;
        previous = current;
    }
    // Python's `len // 2 - 1` reaches -1 only for one sample, which the level gate took.
    let order = lpc_order(sample_rate_hz).min((windowed.len() / 2).saturating_sub(1));
    if order < 3 {
        return Ok(FrameCandidates::without_poles("lpc_failed", order));
    }
    let Some(coeffs) = lpc_coefficients(&windowed, order) else {
        return Ok(FrameCandidates::without_poles("lpc_failed", order));
    };
    let rate = f64::from(sample_rate_hz);
    let mut candidates: Vec<PoleCandidate> = roots(&coeffs)?
        .into_iter()
        .filter(|root| root.im > 0.0)
        .map(|root| {
            let frequency_hz = libm::atan2(root.im, root.re) * rate / (2.0 * PI);
            let bandwidth_hz = pole_bandwidth_hz(root, sample_rate_hz);
            PoleCandidate {
                frequency_hz,
                bandwidth_hz,
                verdict: peak_filter.verdict(frequency_hz, bandwidth_hz, formant_ceiling_hz),
            }
        })
        .collect();
    // Stable, as Python's `list.sort` is.
    candidates.sort_by(|a, b| a.frequency_hz.total_cmp(&b.frequency_hz));
    let outcome = if first_three_accepted(&candidates).is_some() {
        "formants"
    } else {
        "too_few_candidates"
    };
    Ok(FrameCandidates {
        outcome,
        order,
        candidates,
    })
}

/// The LPC order a full frame at this rate is fitted with (18 at 16 kHz).
pub fn lpc_order(sample_rate_hz: u32) -> usize {
    (sample_rate_hz as usize / 1_000 + 2).max(8)
}

/// The conventional pole bandwidth `-fs * ln|root| / pi`.
pub(crate) fn pole_bandwidth_hz(root: Complex, sample_rate_hz: u32) -> f64 {
    -f64::from(sample_rate_hz) * libm::log(libm::hypot(root.re, root.im)) / PI
}

fn first_three_accepted(candidates: &[PoleCandidate]) -> Option<[f64; 3]> {
    let mut accepted = candidates
        .iter()
        .filter(|candidate| candidate.verdict == "accepted")
        .map(|candidate| candidate.frequency_hz);
    Some([accepted.next()?, accepted.next()?, accepted.next()?])
}

/// Both Burg and Levinson-Durbin add the reflection times the reversed coefficients.
/// Update opposite ends together so both use the values from the previous order.
/// The leading one and the new coefficient are outside this slice.
pub(crate) fn reflect_coefficients(mut inner: &mut [f64], reflection: f64) {
    while let [left, rest @ .., right] = inner {
        (*left, *right) = (*left + reflection * *right, *right + reflection * *left);
        inner = rest;
    }
    if let [middle] = inner {
        *middle += reflection * *middle;
    }
}

/// Autocorrelation LPC by the Levinson-Durbin recursion, `None` where the reference
/// gives up (a non-positive energy, an unstable reflection, a vanishing error).
fn lpc_coefficients(samples: &[f64], order: usize) -> Option<Vec<f64>> {
    let autocorr = autocorrelation(samples, order);
    let (&energy, lags) = autocorr.split_first()?;
    if lags.len() != order || energy <= 0.0 {
        return None;
    }
    let mut error = energy;
    let mut coeffs = Vec::with_capacity(order + 1);
    coeffs.push(1.0);
    for (i, &lag) in lags.iter().enumerate() {
        let (_, inner) = coeffs.split_at_mut(1);
        let (previous, _) = lags.split_at(i);
        let dot = inner
            .iter()
            .zip(previous.iter().rev())
            .fold(0.0, |acc, (a, b)| acc + a * b);
        let reflection = -(lag + dot) / error;
        if !reflection.is_finite() || reflection.abs() >= 1.0 {
            return None;
        }
        reflect_coefficients(inner, reflection);
        coeffs.push(reflection);
        error *= 1.0 - reflection * reflection;
        if error <= 1e-12 || !error.is_finite() {
            return None;
        }
    }
    Some(coeffs)
}

#[cfg(test)]
mod tests {
    use super::*;

    /// For a narrow isolated pole the bandwidth is close to the -3 dB width of the
    /// two-pole resonator's power response: for r = 0.98 at 1 kHz and 16 kHz,
    /// -16000 ln(0.98) / pi = 102.9 Hz, and the swept power stays above half its peak over
    /// a band within 1.5 Hz of that.
    #[test]
    fn pole_bandwidth_is_the_minus_3_db_width_of_a_narrow_pole() {
        let rate = 16_000;
        let theta = 2.0 * PI * 1_000.0 / f64::from(rate);
        let root = Complex {
            re: 0.98 * libm::cos(theta),
            im: 0.98 * libm::sin(theta),
        };
        let power = |hz: f64| {
            // 1 / |(1 - p z^-1)(1 - conj(p) z^-1)|^2 at z = exp(i 2 pi hz / rate).
            let w = 2.0 * PI * hz / f64::from(rate);
            let factor = |im: f64| {
                let re = 1.0 - (root.re * libm::cos(w) + im * libm::sin(w));
                let imag = root.re * libm::sin(w) - im * libm::cos(w);
                re * re + imag * imag
            };
            1.0 / (factor(root.im) * factor(-root.im))
        };
        let hz: Vec<f64> = (0..=400_000).map(|i| 800.0 + f64::from(i) * 1e-3).collect();
        let peak = hz.iter().map(|&f| power(f)).fold(0.0, f64::max);
        let above: Vec<f64> = hz
            .iter()
            .copied()
            .filter(|&f| power(f) >= peak / 2.0)
            .collect();
        let measured = above[above.len() - 1] - above[0];

        assert!((measured - 102.9).abs() < 1.5, "{measured}");
        assert!((pole_bandwidth_hz(root, rate) - measured).abs() < 1.5);
    }
}
