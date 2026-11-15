//! `vocal_analyzer.realtime.transport` and the JSON reader and writer, from
//! `vocal_core::{transport, json}`.

use numpy::{IntoPyArray, PyArray1};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::wrap_pyfunction;
use vocal_core::json::{self, WireError};
use vocal_core::transport;

use crate::value_error;

/// The reference's `ValueError` for a message with runtime text.
pub fn wire_error(error: WireError) -> PyErr {
    PyValueError::new_err(error.0)
}

/// Decode interleaved little-endian float32 PCM and downmix to mono.
#[pyfunction]
#[pyo3(signature = (frame, *, channel_count))]
fn decode_float32_pcm<'py>(
    py: Python<'py>,
    frame: &[u8],
    channel_count: usize,
) -> PyResult<Bound<'py, PyArray1<f32>>> {
    transport::decode_float32_pcm(frame, channel_count)
        .map(|mono| mono.into_pyarray(py))
        .map_err(value_error)
}

/// The transport reasons a packet's status gains from its queue state.
#[pyfunction]
#[pyo3(signature = (existing, *, queue_depth, dropped_packets))]
fn status_reasons(existing: Vec<String>, queue_depth: i64, dropped_packets: i64) -> Vec<String> {
    let existing: Vec<&str> = existing.iter().map(String::as_str).collect();
    transport::status_reasons(&existing, queue_depth, dropped_packets)
        .into_iter()
        .map(str::to_owned)
        .collect()
}

/// `json.dumps(json.loads(text), allow_nan=allow_nan)`, for testing the reader and writer.
#[pyfunction]
#[pyo3(signature = (text, *, allow_nan = true))]
fn _json_roundtrip(text: &str, allow_nan: bool) -> PyResult<String> {
    json::parse(text)
        .and_then(|value| value.dump(allow_nan))
        .map_err(wire_error)
}

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(decode_float32_pcm, module)?)?;
    module.add_function(wrap_pyfunction!(status_reasons, module)?)?;
    module.add_function(wrap_pyfunction!(_json_roundtrip, module)?)?;
    Ok(())
}
