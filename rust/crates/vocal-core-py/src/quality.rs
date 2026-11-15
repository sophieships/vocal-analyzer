//! `vocal_analyzer.realtime.quality` from `vocal_core::quality`.

use numpy::{AllowTypeChange, PyArrayLikeDyn, PyUntypedArrayMethods};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyTuple;
use pyo3::wrap_pyfunction;
use vocal_core::quality::{self, DEFAULT_PERIODICITY_FLOOR, MIN_QUALITY_WINDOW_S};

use vocal_core::InvalidArgument;

use crate::value_error;

/// Live voice-quality proxy values, not final voice-quality fields.
#[pyclass(module = "vocal_analyzer_core", frozen, eq)]
#[derive(Debug, PartialEq)]
pub struct RealtimeQualityEstimate {
    inner: quality::RealtimeQualityEstimate,
}

#[pymethods]
impl RealtimeQualityEstimate {
    #[getter]
    fn confidence(&self) -> &'static str {
        self.inner.confidence
    }

    #[getter]
    fn reasons<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyTuple>> {
        PyTuple::new(py, self.inner.reasons)
    }

    #[getter]
    fn periodicity(&self) -> Option<f64> {
        self.inner.periodicity
    }

    #[getter]
    fn brightness(&self) -> Option<f64> {
        self.inner.brightness
    }

    #[getter]
    fn spectral_slope_db_per_octave(&self) -> Option<f64> {
        self.inner.spectral_slope_db_per_octave
    }
}

type Estimator =
    fn(&[f64], u32, f64, f64) -> Result<quality::RealtimeQualityEstimate, InvalidArgument>;

fn estimate_with(
    estimator: Estimator,
    samples: &PyArrayLikeDyn<'_, f64, AllowTypeChange>,
    sample_rate_hz: i64,
    min_window_s: f64,
    periodicity_floor: f64,
) -> PyResult<RealtimeQualityEstimate> {
    let rate = u32::try_from(sample_rate_hz)
        .ok()
        .filter(|&rate| rate > 0)
        .ok_or_else(|| PyValueError::new_err("sample_rate_hz must be positive"))?;
    quality::validate_quality_arguments(rate, min_window_s, periodicity_floor)
        .map_err(value_error)?;
    if samples.ndim() != 1 {
        return Err(PyValueError::new_err("samples must be a mono 1-D array"));
    }
    let samples: Vec<f64> = samples.as_array().iter().copied().collect();
    estimator(&samples, rate, min_window_s, periodicity_floor)
        .map(|inner| RealtimeQualityEstimate { inner })
        .map_err(value_error)
}

/// Return live proxy values, not final voice-quality measurements.
#[pyfunction]
#[pyo3(signature = (
    samples,
    *,
    sample_rate_hz,
    min_window_s = MIN_QUALITY_WINDOW_S,
    periodicity_floor = DEFAULT_PERIODICITY_FLOOR,
))]
fn estimate_live_quality(
    samples: PyArrayLikeDyn<'_, f64, AllowTypeChange>,
    sample_rate_hz: i64,
    min_window_s: f64,
    periodicity_floor: f64,
) -> PyResult<RealtimeQualityEstimate> {
    estimate_with(
        quality::estimate_live_quality,
        &samples,
        sample_rate_hz,
        min_window_s,
        periodicity_floor,
    )
}

/// `estimate_live_quality` before the reference's `round(x, 3)`, for the parity test.
#[pyfunction]
#[pyo3(signature = (
    samples,
    *,
    sample_rate_hz,
    min_window_s = MIN_QUALITY_WINDOW_S,
    periodicity_floor = DEFAULT_PERIODICITY_FLOOR,
))]
fn estimate_live_quality_unrounded(
    samples: PyArrayLikeDyn<'_, f64, AllowTypeChange>,
    sample_rate_hz: i64,
    min_window_s: f64,
    periodicity_floor: f64,
) -> PyResult<RealtimeQualityEstimate> {
    estimate_with(
        quality::estimate_live_quality_unrounded,
        &samples,
        sample_rate_hz,
        min_window_s,
        periodicity_floor,
    )
}

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<RealtimeQualityEstimate>()?;
    module.add_function(wrap_pyfunction!(estimate_live_quality, module)?)?;
    module.add_function(wrap_pyfunction!(estimate_live_quality_unrounded, module)?)?;
    Ok(())
}
