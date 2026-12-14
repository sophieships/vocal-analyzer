//! Python binding for `vocal_core::resonance_snapshot::StreamingSnapshotSession`.

use numpy::{AllowTypeChange, PyArrayLikeDyn, PyUntypedArrayMethods};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use vocal_core::resonance_snapshot_stream::StreamingSnapshotSession;

use crate::transport::wire_error;
use crate::value_error;

/// Streaming personal vowel snapshot calibrator and real-time brightness shift tracker.
#[pyclass(module = "vocal_analyzer_core")]
#[derive(Debug)]
pub struct ResonanceSnapshotSession {
    inner: StreamingSnapshotSession,
}

#[pymethods]
impl ResonanceSnapshotSession {
    #[new]
    fn new(sample_rate_hz: u32) -> PyResult<Self> {
        let inner = StreamingSnapshotSession::new(sample_rate_hz).map_err(value_error)?;
        Ok(Self { inner })
    }

    fn start_calibration(&mut self) {
        self.inner.start_calibration();
    }

    fn finish_calibration(&mut self) -> PyResult<String> {
        let summary = self
            .inner
            .finish_calibration()
            .map_err(|error| PyValueError::new_err(error.code()))?;
        summary.dump(false).map_err(wire_error)
    }

    fn clear_snapshot(&mut self) {
        self.inner.clear_snapshot();
    }

    fn reset_input(&mut self) {
        self.inner.reset_input();
    }

    #[getter]
    fn has_snapshot(&self) -> bool {
        self.inner.has_snapshot()
    }

    fn accept_samples(
        &mut self,
        samples: PyArrayLikeDyn<'_, f32, AllowTypeChange>,
    ) -> PyResult<String> {
        if samples.ndim() != 1 {
            return Err(PyValueError::new_err("samples must be a mono 1-D array"));
        }
        let copied: Vec<f32> = samples.as_array().iter().copied().collect();
        let out = self.inner.accept_samples(&copied).map_err(value_error)?;
        out.dump(false).map_err(wire_error)
    }
}

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<ResonanceSnapshotSession>()?;
    Ok(())
}
