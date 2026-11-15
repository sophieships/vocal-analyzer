//! `vocal_analyzer.realtime.sibilants` from `vocal_core::sibilants`.

use numpy::{AllowTypeChange, PyArrayLike1};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyTuple;
use vocal_core::sibilants;

use crate::sibilant_frames::SibilantCandidateFrame;
use crate::value_error;

/// Rolling aggregate for heuristic sibilant-like fricative candidates.
#[pyclass(module = "vocal_analyzer_core", frozen, eq)]
#[derive(Debug, PartialEq)]
pub struct RealtimeSibilantEstimate {
    inner: sibilants::RealtimeSibilantEstimate,
}

#[pymethods]
impl RealtimeSibilantEstimate {
    #[getter]
    fn confidence(&self) -> &'static str {
        self.inner.confidence
    }
    #[getter]
    fn reasons<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyTuple>> {
        PyTuple::new(py, self.inner.reasons)
    }
    #[getter]
    fn center_of_gravity_hz(&self) -> Option<f64> {
        self.inner.center_of_gravity_hz
    }
    #[getter]
    fn spread_hz(&self) -> Option<f64> {
        self.inner.spread_hz
    }
    #[getter]
    fn skewness(&self) -> Option<f64> {
        self.inner.skewness
    }
    #[getter]
    fn kurtosis(&self) -> Option<f64> {
        self.inner.kurtosis
    }
    #[getter]
    fn segment_count(&self) -> usize {
        self.inner.segment_count
    }
    #[getter]
    fn total_duration_s(&self) -> f64 {
        self.inner.total_duration_s
    }
}

/// Accumulate frame-level sibilant decisions over a trailing window.
#[pyclass(module = "vocal_analyzer_core")]
#[derive(Debug)]
struct StreamingSibilantAccumulator {
    inner: sibilants::StreamingSibilantAccumulator,
}

#[pymethods]
impl StreamingSibilantAccumulator {
    #[new]
    #[pyo3(signature = (*, sample_rate_hz, window_duration_s = 1.0))]
    fn new(sample_rate_hz: i64, window_duration_s: f64) -> PyResult<Self> {
        let rate = u32::try_from(sample_rate_hz)
            .ok()
            .filter(|&rate| rate > 0)
            .ok_or_else(|| PyValueError::new_err("sample_rate_hz must be positive"))?;
        sibilants::StreamingSibilantAccumulator::new(rate, window_duration_s)
            .map(|inner| Self { inner })
            .map_err(value_error)
    }

    #[getter]
    fn sample_rate_hz(&self) -> u32 {
        self.inner.sample_rate_hz()
    }

    #[getter]
    fn window_duration_s(&self) -> f64 {
        self.inner.window_duration_s()
    }

    #[getter]
    fn frame_count(&self) -> usize {
        self.inner.frame_count()
    }

    /// Add one frame decision and advance the trailing window.
    #[pyo3(signature = (*, start_time_s, end_time_s, candidate))]
    fn add_decision(
        &mut self,
        start_time_s: f64,
        end_time_s: f64,
        candidate: Option<SibilantCandidateFrame>,
    ) -> PyResult<()> {
        self.inner
            .add_decision(start_time_s, end_time_s, candidate.map(|frame| frame.inner))
            .map_err(value_error)
    }

    /// Classify and atomically add one raw frame to the trailing window.
    #[pyo3(signature = (frame, *, start_time_s, is_voiced = false))]
    fn add_samples(
        &mut self,
        frame: PyArrayLike1<'_, f64, AllowTypeChange>,
        start_time_s: f64,
        is_voiced: bool,
    ) -> PyResult<Option<SibilantCandidateFrame>> {
        let frame: Vec<f64> = frame.as_array().iter().copied().collect();
        self.inner
            .add_samples(&frame, start_time_s, is_voiced)
            .map(|candidate| candidate.map(|inner| SibilantCandidateFrame { inner }))
            .map_err(value_error)
    }

    /// Return the current rolling sibilant estimate.
    fn metrics(&self) -> RealtimeSibilantEstimate {
        RealtimeSibilantEstimate {
            inner: self.inner.metrics(),
        }
    }

    /// `metrics` before the reference's rounding of the moments and the total duration,
    /// for the parity test.
    fn metrics_unrounded(&self) -> RealtimeSibilantEstimate {
        RealtimeSibilantEstimate {
            inner: self.inner.metrics_unrounded(),
        }
    }
}

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<RealtimeSibilantEstimate>()?;
    module.add_class::<StreamingSibilantAccumulator>()?;
    Ok(())
}
