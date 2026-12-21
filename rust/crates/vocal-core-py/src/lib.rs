//! The `vocal_analyzer_core` Python module: vocal-core for the server, the CLI and the
//! benchmarks.

use numpy::{AllowTypeChange, IntoPyArray, PyArray1, PyArrayLike1, PyArrayLikeDyn};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyTuple;
use vocal_core::InvalidArgument;
use vocal_core::resampling::{self, DEFAULT_NUM_TAPS, RESONANCE_ANALYSIS_RATE_HZ};

mod acoustics;
mod analyzer;
mod batch;
mod config;
mod exercise_scoring;
mod formant_peaks;
mod levels;
mod pitch;
mod prob_pitch;
mod profiles;
mod quality;
mod resonance;
mod resonance_scale;
mod resonance_snapshot;
mod ring_buffer;
mod rolling_stats;
mod saved;
mod sibilant_frames;
mod sibilants;
mod transport;

/// The `ValueError` for an argument the core rejects.
fn value_error(error: InvalidArgument) -> PyErr {
    PyValueError::new_err(error.0)
}

/// Reason codes, published as a tuple.
#[derive(Debug, PartialEq)]
struct Reasons(Vec<&'static str>);

impl<'py> IntoPyObject<'py> for &Reasons {
    type Target = PyTuple;
    type Output = Bound<'py, PyTuple>;
    type Error = PyErr;

    fn into_pyobject(self, py: Python<'py>) -> PyResult<Self::Output> {
        PyTuple::new(py, &self.0)
    }
}

/// Anti-aliasing rational resampler with cross-chunk continuity.
#[pyclass(module = "vocal_analyzer_core")]
#[derive(Debug)]
struct StreamingDecimator {
    inner: resampling::StreamingDecimator,
}

#[pymethods]
impl StreamingDecimator {
    #[new]
    #[pyo3(signature = (*, source_rate_hz, target_rate_hz = RESONANCE_ANALYSIS_RATE_HZ.into(), num_taps = DEFAULT_NUM_TAPS as i64))]
    fn new(source_rate_hz: i64, target_rate_hz: i64, num_taps: i64) -> PyResult<Self> {
        let rate = |hz: i64| {
            u32::try_from(hz).map_err(|_| PyValueError::new_err("sample rates must be positive"))
        };
        let num_taps = usize::try_from(num_taps).unwrap_or(0);
        resampling::StreamingDecimator::new(rate(source_rate_hz)?, rate(target_rate_hz)?, num_taps)
            .map(|inner| Self { inner })
            .map_err(value_error)
    }

    #[getter]
    fn source_rate_hz(&self) -> u32 {
        self.inner.source_rate_hz()
    }

    #[getter]
    fn output_rate_hz(&self) -> u32 {
        self.inner.output_rate_hz()
    }

    #[getter]
    fn is_identity(&self) -> bool {
        self.inner.is_identity()
    }

    /// Decimate one chunk (any shape, flattened in C order) to float32 samples.
    fn process<'py>(
        &mut self,
        py: Python<'py>,
        samples: PyArrayLikeDyn<'py, f64, AllowTypeChange>,
    ) -> Bound<'py, PyArray1<f32>> {
        let samples: Vec<f64> = samples.as_array().iter().copied().collect();
        self.inner.process(&samples).into_pyarray(py)
    }
}

/// Smoothed cepstral peak prominence in dB for mono PCM.
#[pyfunction]
fn extract_cpps(
    py: Python<'_>,
    samples: PyArrayLike1<'_, f64, AllowTypeChange>,
    sample_rate_hz: u32,
) -> Option<f64> {
    let view = samples.as_array();
    let mut pcm = Vec::with_capacity(vocal_core::cpps::input_capacity(view.len())?);
    pcm.extend(view.iter().copied());
    drop(samples);
    py.detach(move || vocal_core::cpps::extract_cpps(pcm, sample_rate_hz))
}

#[pyfunction]
fn decode_mp3<'py>(
    py: Python<'py>,
    data: &[u8],
    max_samples: usize,
) -> PyResult<(Bound<'py, PyArray1<f32>>, u32)> {
    let result = py.detach(|| {
        std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            vocal_core::mp3::decode(data, max_samples)
        }))
    });
    let (samples, rate) = result
        .unwrap_or(Err(InvalidArgument("Invalid MPEG audio data.")))
        .map_err(value_error)?;
    Ok((samples.into_pyarray(py), rate))
}

#[pymodule]
fn vocal_analyzer_core(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(decode_mp3, module)?)?;
    module.add_function(wrap_pyfunction!(extract_cpps, module)?)?;
    module.add_class::<StreamingDecimator>()?;
    module.add_function(wrap_pyfunction!(saved::preprocess, module)?)?;
    module.add_function(wrap_pyfunction!(saved::score_ceiling, module)?)?;
    module.add_function(wrap_pyfunction!(saved::saved_measure, module)?)?;
    module.add_function(wrap_pyfunction!(saved::burg_formants, module)?)?;
    module.add_function(wrap_pyfunction!(saved::resonance_scale_batch, module)?)?;
    acoustics::register(module)?;
    levels::register(module)?;
    batch::register(module)?;
    ring_buffer::register(module)?;
    pitch::register(module)?;
    prob_pitch::register(module)?;
    rolling_stats::register(module)?;
    exercise_scoring::register(module)?;
    formant_peaks::register(module)?;
    profiles::register(module)?;
    resonance::register(module)?;
    resonance_scale::register(module)?;
    resonance_snapshot::register(module)?;
    quality::register(module)?;
    sibilant_frames::register(module)?;
    sibilants::register(module)?;
    transport::register(module)?;
    config::register(module)?;
    analyzer::register(module)?;
    Ok(())
}
