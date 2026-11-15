//! `vocal_analyzer.realtime.transport` and the JSON reader and writer, from
//! `vocal_core::{transport, json}`.

use numpy::{IntoPyArray, PyArray1};
use pyo3::buffer::PyBuffer;
use pyo3::exceptions::{PyBufferError, PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyTuple;
use pyo3::wrap_pyfunction;
use vocal_core::json::{self, WireError};
use vocal_core::transport;

use crate::value_error;

/// The reference's `ValueError` for a message with runtime text.
pub fn wire_error(error: WireError) -> PyErr {
    PyValueError::new_err(error.0)
}

/// The bytes of a PCM frame: any one-dimensional C-contiguous buffer of unsigned bytes
/// (`bytes`, `bytearray`, a `memoryview` of either), as `np.frombuffer` reads them in
/// the reference. A non-contiguous view raises the `BufferError` `np.frombuffer` raises.
pub fn pcm_bytes(frame: &Bound<'_, PyAny>) -> PyResult<Vec<u8>> {
    let buffer = PyBuffer::<u8>::get(frame)?;
    if !buffer.is_c_contiguous() {
        return Err(PyBufferError::new_err(
            "memoryview: underlying buffer is not C-contiguous",
        ));
    }
    if buffer.dimensions() != 1 {
        return Err(PyTypeError::new_err(
            "audio frame must be a one-dimensional byte buffer",
        ));
    }
    buffer.to_vec(frame.py())
}

/// Decode interleaved little-endian float32 PCM and downmix to mono.
#[pyfunction]
#[pyo3(signature = (frame, *, channel_count))]
fn decode_float32_pcm<'py>(
    py: Python<'py>,
    frame: &Bound<'py, PyAny>,
    channel_count: usize,
) -> PyResult<Bound<'py, PyArray1<f32>>> {
    transport::decode_float32_pcm(&pcm_bytes(frame)?, channel_count)
        .map(|mono| mono.into_pyarray(py))
        .map_err(value_error)
}

/// The transport reasons a packet's status gains from its queue state.
#[pyfunction]
#[pyo3(signature = (existing, *, queue_depth, dropped_packets))]
fn status_reasons(
    py: Python<'_>,
    existing: Vec<String>,
    queue_depth: i64,
    dropped_packets: i64,
) -> PyResult<Bound<'_, PyTuple>> {
    let existing: Vec<&str> = existing.iter().map(String::as_str).collect();
    PyTuple::new(
        py,
        transport::status_reasons(&existing, queue_depth, dropped_packets),
    )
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
