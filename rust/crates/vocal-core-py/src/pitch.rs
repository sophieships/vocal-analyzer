//! `vocal_analyzer.realtime.pitch` from `vocal_core::pitch`.

use numpy::{AllowTypeChange, PyArrayLikeDyn, PyUntypedArrayMethods};
use pyo3::exceptions::{PyValueError, PyZeroDivisionError};
use pyo3::prelude::*;
use pyo3::wrap_pyfunction;
use vocal_core::pitch::{
    self, DEFAULT_MIN_CONFIDENCE, DEFAULT_MIN_RMS, DEFAULT_PITCH_CEILING_HZ,
    DEFAULT_PITCH_FLOOR_HZ, PitchOptions,
};

use crate::value_error;

/// Preview F0 estimate from a short backend analysis window.
#[pyclass(module = "vocal_analyzer_core", frozen, eq, get_all)]
#[derive(Debug, PartialEq)]
pub struct PitchEstimate {
    f0_hz: Option<f64>,
    confidence: f64,
    voiced: bool,
    window_duration_s: f64,
    source: &'static str,
    prior_override: bool,
}

impl From<pitch::PitchEstimate> for PitchEstimate {
    fn from(estimate: pitch::PitchEstimate) -> Self {
        Self {
            f0_hz: estimate.f0_hz,
            confidence: estimate.confidence,
            voiced: estimate.voiced,
            window_duration_s: estimate.window_duration_s,
            source: estimate.source,
            prior_override: estimate.prior_override,
        }
    }
}

pub(crate) fn sample_rate(sample_rate_hz: i64) -> PyResult<u32> {
    u32::try_from(sample_rate_hz)
        .ok()
        .filter(|&rate| rate > 0)
        .ok_or_else(|| PyValueError::new_err("sample_rate_hz must be positive"))
}

/// A mono float64 copy of `samples`, as `np.asarray(samples, dtype=np.float64)` reads it.
pub(crate) fn mono(samples: &PyArrayLikeDyn<'_, f64, AllowTypeChange>) -> PyResult<Vec<f64>> {
    if samples.ndim() != 1 {
        return Err(PyValueError::new_err("samples must be a mono 1-D array"));
    }
    Ok(samples.as_array().iter().copied().collect())
}

type Estimator =
    fn(&[f64], u32, &PitchOptions) -> Result<pitch::PitchEstimate, vocal_core::InvalidArgument>;

#[allow(clippy::too_many_arguments)]
fn estimate_with(
    estimator: Estimator,
    samples: &PyArrayLikeDyn<'_, f64, AllowTypeChange>,
    sample_rate_hz: i64,
    pitch_floor_hz: f64,
    pitch_ceiling_hz: f64,
    min_confidence: f64,
    min_rms: f64,
    previous_f0_hz: Option<f64>,
) -> PyResult<PitchEstimate> {
    let rate = sample_rate(sample_rate_hz)?;
    let options = PitchOptions {
        pitch_floor_hz,
        pitch_ceiling_hz,
        min_confidence,
        min_rms,
        previous_f0_hz,
    };
    pitch::validate_pitch_options(rate, &options).map_err(value_error)?;
    let samples = mono(samples)?;
    estimator(&samples, rate, &options)
        .map(PitchEstimate::from)
        .map_err(value_error)
}

/// Estimate preview F0 with FFT-based normalized autocorrelation.
#[pyfunction]
#[pyo3(signature = (
    samples,
    *,
    sample_rate_hz,
    pitch_floor_hz = DEFAULT_PITCH_FLOOR_HZ,
    pitch_ceiling_hz = DEFAULT_PITCH_CEILING_HZ,
    min_confidence = DEFAULT_MIN_CONFIDENCE,
    min_rms = DEFAULT_MIN_RMS,
    previous_f0_hz = None,
))]
fn estimate_f0(
    samples: PyArrayLikeDyn<'_, f64, AllowTypeChange>,
    sample_rate_hz: i64,
    pitch_floor_hz: f64,
    pitch_ceiling_hz: f64,
    min_confidence: f64,
    min_rms: f64,
    previous_f0_hz: Option<f64>,
) -> PyResult<PitchEstimate> {
    estimate_with(
        pitch::estimate_f0,
        &samples,
        sample_rate_hz,
        pitch_floor_hz,
        pitch_ceiling_hz,
        min_confidence,
        min_rms,
        previous_f0_hz,
    )
}

/// `estimate_f0` with `f0_hz` before `round(f0_hz, 2)`, for the parity test.
#[pyfunction]
#[pyo3(signature = (
    samples,
    *,
    sample_rate_hz,
    pitch_floor_hz = DEFAULT_PITCH_FLOOR_HZ,
    pitch_ceiling_hz = DEFAULT_PITCH_CEILING_HZ,
    min_confidence = DEFAULT_MIN_CONFIDENCE,
    min_rms = DEFAULT_MIN_RMS,
    previous_f0_hz = None,
))]
fn estimate_f0_unrounded(
    samples: PyArrayLikeDyn<'_, f64, AllowTypeChange>,
    sample_rate_hz: i64,
    pitch_floor_hz: f64,
    pitch_ceiling_hz: f64,
    min_confidence: f64,
    min_rms: f64,
    previous_f0_hz: Option<f64>,
) -> PyResult<PitchEstimate> {
    estimate_with(
        pitch::estimate_f0_unrounded,
        &samples,
        sample_rate_hz,
        pitch_floor_hz,
        pitch_ceiling_hz,
        min_confidence,
        min_rms,
        previous_f0_hz,
    )
}

/// Normalized autocorrelation of `frame` at the period of `f0_hz`.
#[pyfunction]
#[pyo3(signature = (frame, *, sample_rate_hz, f0_hz))]
fn frame_periodicity_at(
    frame: PyArrayLikeDyn<'_, f64, AllowTypeChange>,
    sample_rate_hz: i64,
    f0_hz: f64,
) -> PyResult<f64> {
    let rate = sample_rate(sample_rate_hz)?;
    if f0_hz == 0.0 {
        return Err(PyZeroDivisionError::new_err("float division by zero"));
    }
    pitch::frame_periodicity_at(&mono(&frame)?, rate, f0_hz).map_err(value_error)
}

/// Return whether odd-harmonic energy supports a lower F0 candidate.
#[pyfunction]
#[pyo3(signature = (samples, *, sample_rate_hz, lower_f0_hz))]
fn has_lower_octave_spectral_support(
    samples: PyArrayLikeDyn<'_, f64, AllowTypeChange>,
    sample_rate_hz: i64,
    lower_f0_hz: f64,
) -> PyResult<bool> {
    let rate = sample_rate(sample_rate_hz)?;
    Ok(pitch::has_lower_octave_spectral_support(
        &mono(&samples)?,
        rate,
        lower_f0_hz,
    ))
}

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<PitchEstimate>()?;
    module.add_function(wrap_pyfunction!(estimate_f0, module)?)?;
    module.add_function(wrap_pyfunction!(estimate_f0_unrounded, module)?)?;
    module.add_function(wrap_pyfunction!(frame_periodicity_at, module)?)?;
    module.add_function(wrap_pyfunction!(has_lower_octave_spectral_support, module)?)?;
    Ok(())
}
