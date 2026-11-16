//! The analyzer's sample ring buffer and hop scheduler, from `vocal_core::ring_buffer`.

use numpy::{AllowTypeChange, IntoPyArray, PyArray1, PyArrayLikeDyn, PyUntypedArrayMethods};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyInt};
use vocal_core::ring_buffer;

use crate::value_error;

fn sample_rate(sample_rate_hz: i64) -> PyResult<u32> {
    u32::try_from(sample_rate_hz)
        .ok()
        .filter(|&rate| rate > 0)
        .ok_or_else(|| PyValueError::new_err("sample_rate_hz must be positive"))
}

/// Fixed-size chronological ring buffer for mono float samples.
#[pyclass(module = "vocal_analyzer_core")]
#[derive(Debug)]
struct MonoRingBuffer {
    inner: ring_buffer::MonoRingBuffer,
}

#[pymethods]
impl MonoRingBuffer {
    #[new]
    #[pyo3(signature = (*, sample_rate_hz, max_duration_s))]
    fn new(sample_rate_hz: i64, max_duration_s: f64) -> PyResult<Self> {
        ring_buffer::MonoRingBuffer::new(sample_rate(sample_rate_hz)?, max_duration_s)
            .map(|inner| Self { inner })
            .map_err(value_error)
    }

    #[getter]
    fn sample_rate_hz(&self) -> u32 {
        self.inner.sample_rate_hz()
    }

    #[getter]
    fn capacity_samples(&self) -> usize {
        self.inner.capacity_samples()
    }

    #[getter]
    fn size(&self) -> usize {
        self.inner.size()
    }

    #[getter]
    fn total_samples_written(&self) -> u64 {
        self.inner.total_samples_written()
    }

    #[getter]
    fn duration_s(&self) -> f64 {
        self.inner.duration_s()
    }

    /// Append mono samples, cast to float32, at a monotonic source timestamp.
    #[pyo3(signature = (samples, *, timestamp_s))]
    fn append(
        &mut self,
        samples: PyArrayLikeDyn<'_, f32, AllowTypeChange>,
        timestamp_s: f64,
    ) -> PyResult<()> {
        self.inner
            .check_timestamp(timestamp_s)
            .map_err(value_error)?;
        if samples.ndim() != 1 {
            return Err(PyValueError::new_err("samples must be a mono 1-D array"));
        }
        let samples: Vec<f32> = samples.as_array().iter().copied().collect();
        self.inner
            .append(&samples, timestamp_s)
            .map_err(value_error)
    }

    fn latest<'py>(&self, py: Python<'py>, duration_s: f64) -> PyResult<Bound<'py, PyArray1<f32>>> {
        let samples = self.inner.latest(duration_s).map_err(value_error)?;
        Ok(samples.into_pyarray(py))
    }

    fn window_ending_at<'py>(
        &self,
        py: Python<'py>,
        sample_index: &Bound<'py, PyAny>,
        duration_s: f64,
    ) -> PyResult<Bound<'py, PyArray1<f32>>> {
        if sample_index.is_instance_of::<PyBool>() || !sample_index.is_instance_of::<PyInt>() {
            return Err(PyValueError::new_err("sample_index must be an integer"));
        }
        if sample_index.lt(0)? {
            return Err(PyValueError::new_err("sample_index must be non-negative"));
        }
        // An index past u64 lies past every written sample, as u64::MAX does.
        let sample_index = sample_index.extract::<u64>().unwrap_or(u64::MAX);
        let samples = self
            .inner
            .window_ending_at(sample_index, duration_s)
            .map_err(value_error)?;
        Ok(samples.into_pyarray(py))
    }

    fn latest_samples<'py>(
        &self,
        py: Python<'py>,
        sample_count: i64,
    ) -> PyResult<Bound<'py, PyArray1<f32>>> {
        let sample_count = usize::try_from(sample_count)
            .map_err(|_| PyValueError::new_err("sample_count must be non-negative"))?;
        Ok(self.inner.latest_samples(sample_count).into_pyarray(py))
    }
}

/// One scheduled analysis frame position.
#[pyclass(module = "vocal_analyzer_core", frozen, eq, get_all)]
#[derive(Debug, PartialEq)]
struct FramePosition {
    packet_index: u64,
    sample_index: u64,
    timestamp_s: f64,
}

/// Emit fixed-hop frame positions across arbitrary packet boundaries.
#[pyclass(module = "vocal_analyzer_core")]
#[derive(Debug)]
struct FrameScheduler {
    inner: ring_buffer::FrameScheduler,
}

#[pymethods]
impl FrameScheduler {
    #[new]
    #[pyo3(signature = (*, sample_rate_hz, hop_duration_s = 0.020))]
    fn new(sample_rate_hz: i64, hop_duration_s: f64) -> PyResult<Self> {
        ring_buffer::FrameScheduler::new(sample_rate(sample_rate_hz)?, hop_duration_s)
            .map(|inner| Self { inner })
            .map_err(value_error)
    }

    #[getter]
    fn sample_rate_hz(&self) -> u32 {
        self.inner.sample_rate_hz()
    }

    #[getter]
    fn hop_samples(&self) -> u64 {
        self.inner.hop_samples()
    }

    #[getter]
    fn samples_seen(&self) -> u64 {
        self.inner.samples_seen()
    }

    /// Advance by one chunk whose timestamp is the first sample's time.
    #[pyo3(signature = (sample_count, *, timestamp_s))]
    fn accept(&mut self, sample_count: i64, timestamp_s: f64) -> PyResult<Vec<FramePosition>> {
        let sample_count = u64::try_from(sample_count)
            .map_err(|_| PyValueError::new_err("sample_count must be non-negative"))?;
        let frames = self
            .inner
            .accept(sample_count, timestamp_s)
            .map_err(value_error)?;
        Ok(frames
            .into_iter()
            .map(|frame| FramePosition {
                packet_index: frame.packet_index,
                sample_index: frame.sample_index,
                timestamp_s: frame.timestamp_s,
            })
            .collect())
    }
}

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<MonoRingBuffer>()?;
    module.add_class::<FramePosition>()?;
    module.add_class::<FrameScheduler>()?;
    Ok(())
}
