//! `vocal_analyzer.realtime.resonance` from `vocal_core::resonance`.

use numpy::{AllowTypeChange, PyArrayLikeDyn};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyTuple};
use vocal_core::formant_peaks::DEFAULT_FORMANT_CEILING_HZ;
use vocal_core::resonance::{self, LIVE_RESONANCE_ESTIMATOR, RESONANCE_WINDOW_S, ResonanceConfig};

use crate::formant_peaks;
use crate::pitch::sample_rate;
use crate::value_error;

/// Experimental live resonance preview values.
#[pyclass(module = "vocal_analyzer_core", frozen, eq)]
#[derive(Debug, PartialEq)]
struct RealtimeResonanceEstimate {
    inner: resonance::RealtimeResonanceEstimate,
}

#[pymethods]
impl RealtimeResonanceEstimate {
    #[getter]
    fn confidence(&self) -> &'static str {
        self.inner.confidence
    }

    #[getter]
    fn reasons<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyTuple>> {
        PyTuple::new(py, &self.inner.reasons)
    }

    #[getter]
    fn f1_median_hz(&self) -> Option<f64> {
        self.inner.f1_median_hz
    }

    #[getter]
    fn f2_median_hz(&self) -> Option<f64> {
        self.inner.f2_median_hz
    }

    #[getter]
    fn f3_median_hz(&self) -> Option<f64> {
        self.inner.f3_median_hz
    }

    #[getter]
    fn formant_dispersion_hz(&self) -> Option<f64> {
        self.inner.formant_dispersion_hz
    }

    /// The reference's `to_dict`: the same keys, `reasons` as a list.
    fn to_dict<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyDict>> {
        let estimate = &self.inner;
        let dict = PyDict::new(py);
        dict.set_item("confidence", estimate.confidence)?;
        dict.set_item("reasons", &estimate.reasons)?;
        dict.set_item("f1_median_hz", estimate.f1_median_hz)?;
        dict.set_item("f2_median_hz", estimate.f2_median_hz)?;
        dict.set_item("f3_median_hz", estimate.f3_median_hz)?;
        dict.set_item("formant_dispersion_hz", estimate.formant_dispersion_hz)?;
        Ok(dict)
    }
}

/// Trailing-window live resonance from per-frame LPC formant estimates.
#[pyclass(module = "vocal_analyzer_core")]
#[derive(Debug)]
struct StreamingResonanceAccumulator {
    inner: resonance::StreamingResonanceAccumulator,
}

#[pymethods]
impl StreamingResonanceAccumulator {
    #[new]
    #[pyo3(signature = (
        *,
        sample_rate_hz,
        window_duration_s = RESONANCE_WINDOW_S,
        formant_ceiling_hz = DEFAULT_FORMANT_CEILING_HZ,
        min_voiced_frames = 3,
        peak_filter = None,
    ))]
    fn new(
        sample_rate_hz: i64,
        window_duration_s: f64,
        formant_ceiling_hz: f64,
        min_voiced_frames: i64,
        peak_filter: Option<&Bound<'_, PyAny>>,
    ) -> PyResult<Self> {
        let min_voiced_frames = usize::try_from(min_voiced_frames)
            .map_err(|_| PyValueError::new_err("min_voiced_frames must be a positive integer"))?;
        let config = ResonanceConfig {
            window_duration_s,
            formant_ceiling_hz,
            min_voiced_frames,
            peak_filter: formant_peaks::peak_filter(peak_filter)?,
        };
        resonance::StreamingResonanceAccumulator::new(sample_rate(sample_rate_hz)?, config)
            .map(|inner| Self { inner })
            .map_err(value_error)
    }

    #[getter]
    fn frame_count(&self) -> usize {
        self.inner.frame_count()
    }

    /// Feed decimated samples (any shape, flattened, cast to float32).
    #[pyo3(signature = (samples, *, min_rms = 1e-4))]
    fn add_samples(
        &mut self,
        samples: PyArrayLikeDyn<'_, f32, AllowTypeChange>,
        min_rms: f64,
    ) -> PyResult<()> {
        let samples: Vec<f32> = samples.as_array().iter().copied().collect();
        self.inner
            .add_samples(&samples, min_rms)
            .map_err(value_error)
    }

    /// The voiced rows `metrics` medians, unrounded, oldest first.
    fn _voiced_rows(&self) -> Vec<(f64, f64, f64)> {
        let rows = self.inner.voiced_rows();
        rows.into_iter().map(|[f1, f2, f3]| (f1, f2, f3)).collect()
    }

    fn metrics(&self) -> RealtimeResonanceEstimate {
        RealtimeResonanceEstimate {
            inner: self.inner.metrics(),
        }
    }

    /// `metrics` before the reference's `round(x, 1)`, for the parity test.
    fn metrics_unrounded(&self) -> RealtimeResonanceEstimate {
        RealtimeResonanceEstimate {
            inner: self.inner.metrics_unrounded(),
        }
    }
}

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add("LIVE_RESONANCE_ESTIMATOR", LIVE_RESONANCE_ESTIMATOR)?;
    module.add_class::<RealtimeResonanceEstimate>()?;
    module.add_class::<StreamingResonanceAccumulator>()?;
    Ok(())
}
