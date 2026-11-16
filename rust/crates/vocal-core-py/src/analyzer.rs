//! `vocal_analyzer.realtime.analyzer.StreamingAnalyzer` and
//! `BrowserRealtimeSession.accept_pcm_json`, from `vocal_core::{analyzer, session}`.
//!
//! Packets cross as the JSON text `json.dumps([packet.to_dict(), ...], allow_nan=False)`
//! writes. The latency clock is Rust's monotonic `Instant` unless the caller passes
//! `clock`, a callable returning milliseconds. Each call analyzes detached from the
//! interpreter, so other Python threads run while it does.

use std::time::Instant;

use numpy::{AllowTypeChange, PyArrayLikeDyn, PyUntypedArrayMethods};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use vocal_core::analyzer;
use vocal_core::config::AnalyzerConfig;
use vocal_core::packet::packets_json;
use vocal_core::session;

use crate::transport::{pcm_bytes, wire_error};
use crate::value_error;

/// The live analyzer over mono PCM, configured by a `RealtimeConfig` wire JSON.
#[pyclass(module = "vocal_analyzer_core")]
#[derive(Debug)]
pub struct StreamingAnalyzer {
    inner: analyzer::StreamingAnalyzer,
    clock: Option<Py<PyAny>>,
    started: Instant,
}

impl StreamingAnalyzer {
    /// Run `step` detached from the interpreter, so other Python threads run meanwhile,
    /// with the latency clock; an error the clock raises wins over the step's. A Python
    /// `clock` is called attached again, once per reading.
    fn with_clock<T: Send>(
        &mut self,
        py: Python<'_>,
        step: impl Send
        + FnOnce(&mut analyzer::StreamingAnalyzer, &mut dyn FnMut() -> f64) -> PyResult<T>,
    ) -> PyResult<T> {
        let started = self.started;
        let inner = &mut self.inner;
        let clock = self.clock.as_ref();
        py.detach(move || {
            let mut clock_error = None;
            let result = match clock {
                None => step(inner, &mut || started.elapsed().as_secs_f64() * 1000.0),
                Some(clock) => {
                    let mut read = || {
                        Python::attach(|py| {
                            clock.call0(py).and_then(|value| value.extract::<f64>(py))
                        })
                        .unwrap_or_else(|error| {
                            clock_error.get_or_insert(error);
                            0.0
                        })
                    };
                    step(inner, &mut read)
                }
            };
            match clock_error {
                Some(error) => Err(error),
                None => result,
            }
        })
    }
}

#[pymethods]
impl StreamingAnalyzer {
    #[new]
    #[pyo3(signature = (config_json, *, clock = None))]
    fn new(config_json: &str, clock: Option<Py<PyAny>>) -> PyResult<Self> {
        let config = AnalyzerConfig::from_json(config_json).map_err(wire_error)?;
        Ok(Self {
            inner: analyzer::StreamingAnalyzer::new(config).map_err(value_error)?,
            clock,
            started: Instant::now(),
        })
    }

    /// `accept_samples`, its packets as a JSON array. The rate is compared with Python's
    /// `!=`, as the reference compares it, so any value equal to the configured rate passes.
    #[pyo3(signature = (samples, *, sample_rate_hz, timestamp_s))]
    fn accept_samples(
        &mut self,
        py: Python<'_>,
        samples: PyArrayLikeDyn<'_, f32, AllowTypeChange>,
        sample_rate_hz: &Bound<'_, PyAny>,
        timestamp_s: f64,
    ) -> PyResult<String> {
        let configured = self.inner.config().sample_rate_hz;
        if sample_rate_hz.ne(configured)? {
            return Err(PyValueError::new_err(
                "sample_rate_hz must match RealtimeConfig.sample_rate_hz",
            ));
        }
        if samples.ndim() != 1 {
            return Err(PyValueError::new_err("samples must be a mono 1-D array"));
        }
        let copied: Vec<f32> = samples.as_array().iter().copied().collect();
        // Release the NumPy borrow while attached: its release reads the array's shape and
        // dtype, which another thread may change while the call runs detached.
        drop(samples);
        self.with_clock(py, |inner, clock| {
            let packets = inner
                .accept_samples(&copied, configured, timestamp_s, clock)
                .map_err(value_error)?;
            packets_json(&packets).map_err(wire_error)
        })
    }

    /// `BrowserRealtimeSession.accept_pcm_json`: little-endian float32 PCM with the
    /// session's channel count, in any C-contiguous byte buffer, and `accept_pcm`'s keyword
    /// arguments as JSON.
    fn accept_pcm_json(
        &mut self,
        py: Python<'_>,
        pcm: &Bound<'_, PyAny>,
        meta_json: &str,
    ) -> PyResult<String> {
        // `pcm_bytes` copies the buffer and releases it before the call detaches.
        let pcm = pcm_bytes(pcm)?;
        self.with_clock(py, |inner, clock| {
            session::accept_pcm_json(inner, &pcm, meta_json, clock).map_err(wire_error)
        })
    }
}

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<StreamingAnalyzer>()?;
    Ok(())
}
