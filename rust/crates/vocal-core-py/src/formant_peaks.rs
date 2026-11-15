//! `vocal_analyzer.realtime.formant_peaks` from `vocal_core::formant_peaks`, with the
//! shipped peak filter.

use numpy::{AllowTypeChange, PyArrayLikeDyn};
use pyo3::prelude::*;
use pyo3::types::PyTuple;
use pyo3::wrap_pyfunction;
use vocal_core::formant_peaks::{self, SHIPPED_PEAK_FILTER};

use crate::pitch::{mono, sample_rate};
use crate::value_error;

/// One positive-frequency LPC pole and what the peak filter made of it.
#[pyclass(module = "vocal_analyzer_core", frozen, eq, get_all)]
#[derive(Debug, PartialEq)]
struct PoleCandidate {
    frequency_hz: f64,
    bandwidth_hz: f64,
    verdict: &'static str,
}

/// F1 to F3 of one frame, or `None` without three accepted poles.
#[pyfunction]
#[pyo3(signature = (frame, *, sample_rate_hz, formant_ceiling_hz, min_rms = 1e-4))]
fn estimate_frame_formants(
    frame: PyArrayLikeDyn<'_, f64, AllowTypeChange>,
    sample_rate_hz: i64,
    formant_ceiling_hz: f64,
    min_rms: f64,
) -> PyResult<Option<(f64, f64, f64)>> {
    let formants = formant_peaks::estimate_frame_formants(
        &mono(&frame)?,
        sample_rate(sample_rate_hz)?,
        formant_ceiling_hz,
        min_rms,
        &SHIPPED_PEAK_FILTER,
    )
    .map_err(value_error)?;
    Ok(formants.map(|[f1, f2, f3]| (f1, f2, f3)))
}

/// `(outcome, lpc_order, candidates)` for one frame, as the reference's private
/// `_frame_candidates` returns them.
#[pyfunction]
#[pyo3(name = "_frame_candidates", signature = (frame, *, sample_rate_hz, formant_ceiling_hz, min_rms))]
fn frame_candidates<'py>(
    py: Python<'py>,
    frame: PyArrayLikeDyn<'py, f64, AllowTypeChange>,
    sample_rate_hz: i64,
    formant_ceiling_hz: f64,
    min_rms: f64,
) -> PyResult<(&'static str, usize, Bound<'py, PyTuple>)> {
    let found = formant_peaks::frame_candidates(
        &mono(&frame)?,
        sample_rate(sample_rate_hz)?,
        formant_ceiling_hz,
        min_rms,
        &SHIPPED_PEAK_FILTER,
    )
    .map_err(value_error)?;
    let candidates = found.candidates.into_iter().map(|c| PoleCandidate {
        frequency_hz: c.frequency_hz,
        bandwidth_hz: c.bandwidth_hz,
        verdict: c.verdict,
    });
    Ok((found.outcome, found.order, PyTuple::new(py, candidates)?))
}

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<PoleCandidate>()?;
    module.add_function(wrap_pyfunction!(estimate_frame_formants, module)?)?;
    module.add_function(wrap_pyfunction!(frame_candidates, module)?)?;
    Ok(())
}
