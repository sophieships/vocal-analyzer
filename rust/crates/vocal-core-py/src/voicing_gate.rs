//! `vocal_analyzer.realtime.voicing_gate` from `vocal_core::voicing_gate`.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use vocal_core::voicing_gate::{self, VoicingGateConfig};

use crate::value_error;

/// The voicing level gate for one live take, as linear RMS.
#[pyclass(module = "vocal_analyzer_core")]
#[derive(Debug)]
struct VoicingGate {
    inner: voicing_gate::VoicingGate,
}

#[pymethods]
impl VoicingGate {
    /// `config` is a `RealtimeConfig`, or any object with its `min_level_dbfs`,
    /// `packet_duration_s` and `sample_rate_hz` attributes.
    #[new]
    #[pyo3(signature = (config, *, seed_duration_s))]
    fn new(config: &Bound<'_, PyAny>, seed_duration_s: f64) -> PyResult<Self> {
        let sample_rate_hz = config.getattr("sample_rate_hz")?.extract::<i64>()?;
        let config = VoicingGateConfig {
            min_level_dbfs: config.getattr("min_level_dbfs")?.extract()?,
            packet_duration_s: config.getattr("packet_duration_s")?.extract()?,
            sample_rate_hz: u32::try_from(sample_rate_hz)
                .map_err(|_| PyValueError::new_err("sample_rate_hz must be positive"))?,
        };
        voicing_gate::VoicingGate::new(config, seed_duration_s)
            .map(|inner| Self { inner })
            .map_err(value_error)
    }

    /// Record one packet once its voicing is decided.
    #[pyo3(signature = (rms, *, voiced, end_sample))]
    fn observe(&mut self, rms: f64, voiced: bool, end_sample: u64) {
        self.inner.observe(rms, voiced, end_sample);
    }

    /// The linear RMS a frame must clear to read as voiced.
    fn min_voiced_rms(&self) -> f64 {
        self.inner.min_voiced_rms()
    }
}

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<VoicingGate>()?;
    Ok(())
}
