//! Live voice-quality proxies, from `vocal_core::quality`.

use numpy::{AllowTypeChange, PyArrayLikeDyn};
use pyo3::prelude::*;
use pyo3::types::PyTuple;
use pyo3::wrap_pyfunction;
use vocal_core::quality::{self, DEFAULT_PERIODICITY_FLOOR, MIN_QUALITY_WINDOW_S};

use crate::pitch::{mono, sample_rate};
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
    let rate = sample_rate(sample_rate_hz)?;
    quality::validate_quality_arguments(rate, min_window_s, periodicity_floor)
        .map_err(value_error)?;
    quality::estimate_live_quality(&mono(&samples)?, rate, min_window_s, periodicity_floor)
        .map(|inner| RealtimeQualityEstimate { inner })
        .map_err(value_error)
}

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<RealtimeQualityEstimate>()?;
    module.add_function(wrap_pyfunction!(estimate_live_quality, module)?)?;
    Ok(())
}
