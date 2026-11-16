//! `vocal_analyzer.realtime.formant_peaks` from `vocal_core::formant_peaks`.

use numpy::{AllowTypeChange, PyArrayLikeDyn};
use pyo3::prelude::*;
use pyo3::types::PyTuple;
use pyo3::wrap_pyfunction;
use vocal_core::formant_peaks::{self, PeakFilter, SHIPPED_PEAK_FILTER};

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

/// A reference `PeakFilter` (any object with its two bandwidth bounds) as the core's;
/// `None` is the reference's default, `SHIPPED_PEAK_FILTER`.
pub(crate) fn peak_filter(filter: Option<&Bound<'_, PyAny>>) -> PyResult<PeakFilter> {
    let Some(filter) = filter else {
        return Ok(SHIPPED_PEAK_FILTER);
    };
    PeakFilter::new(
        filter.getattr("min_bandwidth_hz")?.extract()?,
        filter.getattr("max_bandwidth_hz")?.extract()?,
    )
    .map_err(value_error)
}

/// F1 to F3 of one frame, or `None` without three accepted poles.
#[pyfunction]
#[pyo3(signature = (frame, *, sample_rate_hz, formant_ceiling_hz, min_rms = 1e-4, peak_filter = None))]
fn estimate_frame_formants(
    frame: PyArrayLikeDyn<'_, f64, AllowTypeChange>,
    sample_rate_hz: i64,
    formant_ceiling_hz: f64,
    min_rms: f64,
    peak_filter: Option<&Bound<'_, PyAny>>,
) -> PyResult<Option<(f64, f64, f64)>> {
    let formants = formant_peaks::estimate_frame_formants(
        &mono(&frame)?,
        sample_rate(sample_rate_hz)?,
        formant_ceiling_hz,
        min_rms,
        &self::peak_filter(peak_filter)?,
    )
    .map_err(value_error)?;
    Ok(formants.map(|[f1, f2, f3]| (f1, f2, f3)))
}

/// `(outcome, lpc_order, candidates)` for one frame, as the reference's private
/// `_frame_candidates` returns them.
#[pyfunction]
#[pyo3(name = "_frame_candidates", signature = (frame, *, sample_rate_hz, formant_ceiling_hz, min_rms, peak_filter))]
fn frame_candidates<'py>(
    py: Python<'py>,
    frame: PyArrayLikeDyn<'py, f64, AllowTypeChange>,
    sample_rate_hz: i64,
    formant_ceiling_hz: f64,
    min_rms: f64,
    peak_filter: &Bound<'py, PyAny>,
) -> PyResult<(&'static str, usize, Bound<'py, PyTuple>)> {
    let found = formant_peaks::frame_candidates(
        &mono(&frame)?,
        sample_rate(sample_rate_hz)?,
        formant_ceiling_hz,
        min_rms,
        &self::peak_filter(Some(peak_filter))?,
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
