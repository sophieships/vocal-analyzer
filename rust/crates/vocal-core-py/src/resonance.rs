//! Live resonance from `vocal_core::resonance`: the streaming accumulator the analyzer
//! runs, and `estimate_live_resonance`, the same frames over one buffer.

use numpy::{AllowTypeChange, PyArrayLikeDyn};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyTuple};
use vocal_core::formant_peaks::DEFAULT_FORMANT_CEILING_HZ;
use vocal_core::resonance::{
    self, FRAME_DURATION_S, HOP_DURATION_S, LIVE_RESONANCE_ESTIMATOR, MIN_RESONANCE_WINDOW_S,
    RESONANCE_WINDOW_S, ResonanceConfig,
};
use vocal_core::rounding::round_to_int;

use crate::formant_peaks;
use crate::pitch::{mono, sample_rate};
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

    /// The packet's resonance fields: `reasons` as a list.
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

    fn metrics(&self) -> RealtimeResonanceEstimate {
        RealtimeResonanceEstimate {
            inner: self.inner.metrics(),
        }
    }
}

fn warming_up() -> RealtimeResonanceEstimate {
    RealtimeResonanceEstimate {
        inner: resonance::RealtimeResonanceEstimate {
            confidence: "unavailable",
            reasons: vec!["warming_up"],
            f1_median_hz: None,
            f2_median_hz: None,
            f3_median_hz: None,
            formant_dispersion_hz: None,
        },
    }
}

/// Live resonance over one buffer: the medians of the voiced 30 ms frames at a 20 ms
/// hop, as the accumulator takes them over its trailing window.
///
/// `min_rms` is the voicing level gate (linear RMS) shared with the pitch estimator, so
/// low-level periodic room noise cannot produce formant rows. Under 120 ms of samples,
/// or fewer than one frame, the estimate is unavailable with reason `warming_up`.
#[pyfunction]
#[pyo3(signature = (
    samples,
    *,
    sample_rate_hz,
    formant_ceiling_hz = DEFAULT_FORMANT_CEILING_HZ,
    min_voiced_frames = 3,
    min_rms = 1e-4,
    peak_filter = None,
))]
fn estimate_live_resonance(
    samples: PyArrayLikeDyn<'_, f64, AllowTypeChange>,
    sample_rate_hz: i64,
    formant_ceiling_hz: f64,
    min_voiced_frames: i64,
    min_rms: f64,
    peak_filter: Option<&Bound<'_, PyAny>>,
) -> PyResult<RealtimeResonanceEstimate> {
    let rate = sample_rate(sample_rate_hz)?;
    if !formant_ceiling_hz.is_finite() || formant_ceiling_hz <= 0.0 {
        return Err(PyValueError::new_err(
            "formant_ceiling_hz must be finite and positive",
        ));
    }
    if !min_rms.is_finite() || min_rms < 0.0 {
        return Err(PyValueError::new_err(
            "min_rms must be finite and non-negative",
        ));
    }
    let min_voiced_frames = usize::try_from(min_voiced_frames)
        .ok()
        .filter(|&frames| frames > 0)
        .ok_or_else(|| PyValueError::new_err("min_voiced_frames must be a positive integer"))?;
    let filter = formant_peaks::peak_filter(peak_filter)?;
    let samples = mono(&samples)?;
    if !samples.iter().all(|sample| sample.is_finite()) {
        return Err(PyValueError::new_err("samples must be finite"));
    }
    let rate_hz = f64::from(rate);
    if samples.len() as f64 / rate_hz < MIN_RESONANCE_WINDOW_S {
        return Ok(warming_up());
    }
    let frame = round_to_int(FRAME_DURATION_S * rate_hz)
        .map_err(value_error)?
        .max(1) as usize;
    let hop = round_to_int(HOP_DURATION_S * rate_hz)
        .map_err(value_error)?
        .max(1) as usize;
    if samples.len() < frame {
        return Ok(warming_up());
    }
    let mut rows = Vec::new();
    for start in (0..=samples.len() - frame).step_by(hop) {
        let row = resonance::voiced_frame_formants(
            &samples[start..start + frame],
            rate,
            formant_ceiling_hz,
            min_rms,
            &filter,
        )
        .map_err(value_error)?;
        rows.extend(row);
    }
    Ok(RealtimeResonanceEstimate {
        inner: resonance::median_resonance_estimate(&rows, formant_ceiling_hz, min_voiced_frames),
    })
}

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add("LIVE_RESONANCE_ESTIMATOR", LIVE_RESONANCE_ESTIMATOR)?;
    module.add_class::<RealtimeResonanceEstimate>()?;
    module.add_class::<StreamingResonanceAccumulator>()?;
    module.add_function(pyo3::wrap_pyfunction!(estimate_live_resonance, module)?)?;
    Ok(())
}
