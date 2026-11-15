//! The `vocal_analyzer.engine.sibilants` frame and segment decisions the live path uses,
//! from `vocal_core::sibilant_frames`.

use numpy::{AllowTypeChange, IntoPyArray, PyArray1, PyArrayLike1, PyUntypedArrayMethods};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyTuple;
use pyo3::wrap_pyfunction;
use vocal_core::sibilant_frames;

/// One accepted high-frequency fricative candidate frame.
#[pyclass(module = "vocal_analyzer_core", frozen, eq, from_py_object)]
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct SibilantCandidateFrame {
    pub inner: sibilant_frames::SibilantCandidateFrame,
}

#[pymethods]
impl SibilantCandidateFrame {
    /// The reference dataclass's constructor, fields in its order.
    #[new]
    #[allow(clippy::too_many_arguments)]
    fn new(
        start_time: f64,
        end_time: f64,
        center_time: f64,
        center_of_gravity_hz: f64,
        spread_hz: f64,
        skewness: f64,
        kurtosis: f64,
        high_band_ratio: f64,
        high_band_db_relative: f64,
        zero_crossing_rate: f64,
    ) -> Self {
        Self {
            inner: sibilant_frames::SibilantCandidateFrame {
                start_time,
                end_time,
                center_time,
                center_of_gravity_hz,
                spread_hz,
                skewness,
                kurtosis,
                high_band_ratio,
                high_band_db_relative,
                zero_crossing_rate,
            },
        }
    }

    #[getter]
    fn start_time(&self) -> f64 {
        self.inner.start_time
    }
    #[getter]
    fn end_time(&self) -> f64 {
        self.inner.end_time
    }
    #[getter]
    fn center_time(&self) -> f64 {
        self.inner.center_time
    }
    #[getter]
    fn center_of_gravity_hz(&self) -> f64 {
        self.inner.center_of_gravity_hz
    }
    #[getter]
    fn spread_hz(&self) -> f64 {
        self.inner.spread_hz
    }
    #[getter]
    fn skewness(&self) -> f64 {
        self.inner.skewness
    }
    #[getter]
    fn kurtosis(&self) -> f64 {
        self.inner.kurtosis
    }
    #[getter]
    fn high_band_ratio(&self) -> f64 {
        self.inner.high_band_ratio
    }
    #[getter]
    fn high_band_db_relative(&self) -> f64 {
        self.inner.high_band_db_relative
    }
    #[getter]
    fn zero_crossing_rate(&self) -> f64 {
        self.inner.zero_crossing_rate
    }
}

/// Reusable spectral view for one fixed-duration sibilant frame.
#[pyclass(module = "vocal_analyzer_core", frozen)]
#[derive(Debug)]
pub struct SibilantFrameSpectralView {
    inner: sibilant_frames::SibilantFrameSpectralView,
}

#[pymethods]
impl SibilantFrameSpectralView {
    #[getter]
    fn start_time(&self) -> f64 {
        self.inner.start_time
    }
    #[getter]
    fn end_time(&self) -> f64 {
        self.inner.end_time
    }
    #[getter]
    fn center_time(&self) -> f64 {
        self.inner.center_time
    }
    #[getter]
    fn freqs<'py>(&self, py: Python<'py>) -> Bound<'py, PyArray1<f64>> {
        self.inner.freqs.clone().into_pyarray(py)
    }
    #[getter]
    fn power<'py>(&self, py: Python<'py>) -> Bound<'py, PyArray1<f64>> {
        self.inner.power.clone().into_pyarray(py)
    }
    #[getter]
    fn high_power(&self) -> f64 {
        self.inner.high_power
    }
    #[getter]
    fn total_power(&self) -> f64 {
        self.inner.total_power
    }
    #[getter]
    fn zero_crossing_rate(&self) -> f64 {
        self.inner.zero_crossing_rate
    }
}

/// Merged candidate frames that form one sibilant-like segment.
#[pyclass(module = "vocal_analyzer_core", frozen)]
#[derive(Debug)]
pub struct SibilantSegment {
    inner: sibilant_frames::SibilantSegment,
}

#[pymethods]
impl SibilantSegment {
    #[getter]
    fn start_time(&self) -> f64 {
        self.inner.start_time
    }
    #[getter]
    fn end_time(&self) -> f64 {
        self.inner.end_time
    }
    #[getter]
    fn duration(&self) -> f64 {
        self.inner.duration()
    }
    #[getter]
    fn frames<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyTuple>> {
        let frames = self
            .inner
            .frames
            .iter()
            .map(|&inner| SibilantCandidateFrame { inner });
        PyTuple::new(py, frames)
    }
}

/// Build the reusable spectral view for one candidate frame.
#[pyfunction]
#[pyo3(signature = (frame, sample_rate_hz, *, start_time_s))]
fn build_sibilant_frame_view(
    frame: PyArrayLike1<'_, f64, AllowTypeChange>,
    sample_rate_hz: f64,
    start_time_s: f64,
) -> Option<SibilantFrameSpectralView> {
    let frame: Vec<f64> = frame.as_array().iter().copied().collect();
    sibilant_frames::build_sibilant_frame_view(&frame, sample_rate_hz, start_time_s)
        .map(|inner| SibilantFrameSpectralView { inner })
}

/// Apply the heuristic candidate decision to one frame spectral view.
///
/// `voiced_times` must be empty, as the live path passes it: the voiced-time veto
/// (`is_near_voiced_time`) serves only saved analysis and is not ported.
#[pyfunction]
#[pyo3(signature = (view, *, peak_high_power, voiced_times))]
fn decide_sibilant_candidate_frame(
    view: &SibilantFrameSpectralView,
    peak_high_power: f64,
    voiced_times: PyArrayLike1<'_, f64, AllowTypeChange>,
) -> PyResult<Option<SibilantCandidateFrame>> {
    if voiced_times.len() != 0 {
        return Err(PyValueError::new_err(
            "voiced_times must be empty: the voiced-time veto is not ported",
        ));
    }
    Ok(
        sibilant_frames::decide_sibilant_candidate_frame(&view.inner, peak_high_power)
            .map(|inner| SibilantCandidateFrame { inner }),
    )
}

/// Form accepted sibilant segments from candidate frames.
#[pyfunction]
fn form_sibilant_segments(frames: Vec<SibilantCandidateFrame>) -> Vec<SibilantSegment> {
    let frames: Vec<_> = frames.iter().map(|frame| frame.inner).collect();
    sibilant_frames::form_sibilant_segments(&frames)
        .into_iter()
        .map(|inner| SibilantSegment { inner })
        .collect()
}

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<SibilantCandidateFrame>()?;
    module.add_class::<SibilantFrameSpectralView>()?;
    module.add_class::<SibilantSegment>()?;
    module.add_function(wrap_pyfunction!(build_sibilant_frame_view, module)?)?;
    module.add_function(wrap_pyfunction!(decide_sibilant_candidate_frame, module)?)?;
    module.add_function(wrap_pyfunction!(form_sibilant_segments, module)?)?;
    Ok(())
}
