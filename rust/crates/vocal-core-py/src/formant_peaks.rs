//! The live LPC pole fit from `vocal_core::formant_peaks`, and its research view.
//!
//! `inspect_frame_formants` and `NARROW_PEAK_FILTER` serve tests and diagnostics, never
//! the live path: the view lists every pole of one frame with the verdict a peak filter
//! gives it, so a missing estimate can be told apart from a wrong one.

use numpy::{AllowTypeChange, PyArrayLikeDyn};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyTuple;
use pyo3::wrap_pyfunction;
use vocal_core::formant_peaks::{
    self, DEFAULT_FORMANT_CEILING_HZ, MIN_VOICED_CONFIDENCE, PeakFilter as CorePeakFilter,
    SHIPPED_PEAK_FILTER as CORE_SHIPPED_PEAK_FILTER,
};
use vocal_core::pitch::{PitchOptions, estimate_f0};

use crate::pitch::{mono, sample_rate};
use crate::value_error;

/// Which LPC poles count as formant candidates; both bandwidth bounds are strict.
///
/// Bandwidth is the conventional pole bandwidth `B = -fs * ln(r) / pi` of a pole of
/// radius `r` at sample rate `fs`, approximately the -3 dB width of a narrow isolated
/// peak. A pole whose frequency or bandwidth is not finite is rejected as `non_finite`.
#[pyclass(module = "vocal_analyzer_core", frozen, eq, get_all)]
#[derive(Debug, Clone, PartialEq)]
pub struct PeakFilter {
    name: String,
    min_bandwidth_hz: f64,
    max_bandwidth_hz: f64,
}

#[pymethods]
impl PeakFilter {
    #[new]
    #[pyo3(signature = (name, *, min_bandwidth_hz, max_bandwidth_hz))]
    fn new(name: String, min_bandwidth_hz: f64, max_bandwidth_hz: f64) -> PyResult<Self> {
        CorePeakFilter::new(min_bandwidth_hz, max_bandwidth_hz).map_err(value_error)?;
        Ok(Self {
            name,
            min_bandwidth_hz,
            max_bandwidth_hz,
        })
    }

    /// The pole's verdict: `"accepted"` or the first bound it fails.
    fn verdict(
        &self,
        frequency_hz: f64,
        bandwidth_hz: f64,
        formant_ceiling_hz: f64,
    ) -> &'static str {
        self.core()
            .verdict(frequency_hz, bandwidth_hz, formant_ceiling_hz)
    }
}

impl PeakFilter {
    fn core(&self) -> CorePeakFilter {
        CorePeakFilter {
            min_bandwidth_hz: self.min_bandwidth_hz,
            max_bandwidth_hz: self.max_bandwidth_hz,
        }
    }
}

/// One positive-frequency LPC pole and what the peak filter made of it.
#[pyclass(module = "vocal_analyzer_core", frozen, eq, get_all)]
#[derive(Debug, Clone, PartialEq)]
struct PoleCandidate {
    frequency_hz: f64,
    bandwidth_hz: f64,
    verdict: &'static str,
}

/// Everything one frame's formant pick rests on.
///
/// `candidates` lists every positive-frequency pole in frequency order; `formants_hz` is
/// the first three accepted ones when `outcome` is `"formants"`. `lpc_order` is 0 when no
/// LPC ran.
#[pyclass(module = "vocal_analyzer_core", frozen, get_all)]
#[derive(Debug)]
struct FrameFormantDiagnostics {
    sample_rate_hz: u32,
    frame_samples: usize,
    lpc_order: usize,
    formant_ceiling_hz: f64,
    peak_filter: String,
    voiced: bool,
    pitch_confidence: f64,
    outcome: &'static str,
    candidates: Py<PyTuple>,
    formants_hz: Option<(f64, f64, f64)>,
}

/// A `PeakFilter` (any object with the two bandwidth bounds) as the core's; `None` is
/// `SHIPPED_PEAK_FILTER`.
pub(crate) fn peak_filter(filter: Option<&Bound<'_, PyAny>>) -> PyResult<CorePeakFilter> {
    let Some(filter) = filter else {
        return Ok(CORE_SHIPPED_PEAK_FILTER);
    };
    CorePeakFilter::new(
        filter.getattr("min_bandwidth_hz")?.extract()?,
        filter.getattr("max_bandwidth_hz")?.extract()?,
    )
    .map_err(value_error)
}

/// Explain one frame's formant pick: voicing, every pole and its verdict.
///
/// The poles are listed even for an unvoiced frame, which the live path would not
/// analyze. Raises `ValueError` for a non-positive sample rate, or for a frame that is
/// not 1-D or holds fewer samples than the full LPC order at that rate needs (38 at
/// 16 kHz), because the fit would then run at a lower order than the live path's.
#[pyfunction]
#[pyo3(signature = (
    frame,
    *,
    sample_rate_hz,
    formant_ceiling_hz = DEFAULT_FORMANT_CEILING_HZ,
    min_rms = 1e-4,
    peak_filter = None,
))]
fn inspect_frame_formants(
    py: Python<'_>,
    frame: PyArrayLikeDyn<'_, f64, AllowTypeChange>,
    sample_rate_hz: i64,
    formant_ceiling_hz: f64,
    min_rms: f64,
    peak_filter: Option<Bound<'_, PeakFilter>>,
) -> PyResult<FrameFormantDiagnostics> {
    let rate = sample_rate(sample_rate_hz)?;
    let filter = match &peak_filter {
        Some(filter) => filter.get().clone(),
        None => shipped_peak_filter(),
    };
    let min_samples = 2 * (formant_peaks::lpc_order(rate) + 1);
    let samples = mono(&frame)
        .ok()
        .filter(|samples| samples.len() >= min_samples)
        .ok_or_else(|| {
            PyValueError::new_err(format!(
                "frame must be a 1-D array of at least {min_samples} samples at {rate} Hz"
            ))
        })?;
    let options = PitchOptions {
        min_rms,
        ..PitchOptions::default()
    };
    let pitch = estimate_f0(&samples, rate, &options).map_err(value_error)?;
    let voiced = pitch.voiced && pitch.confidence >= MIN_VOICED_CONFIDENCE;
    let found = formant_peaks::frame_candidates(
        &samples,
        rate,
        formant_ceiling_hz,
        min_rms,
        &filter.core(),
    )
    .map_err(value_error)?;
    let outcome = if found.outcome != "below_level" && !voiced {
        "unvoiced"
    } else {
        found.outcome
    };
    let mut accepted = found
        .candidates
        .iter()
        .filter(|candidate| candidate.verdict == "accepted")
        .map(|candidate| candidate.frequency_hz);
    let formants_hz = match (outcome, accepted.next(), accepted.next(), accepted.next()) {
        ("formants", Some(f1), Some(f2), Some(f3)) => Some((f1, f2, f3)),
        _ => None,
    };
    let candidates = found.candidates.iter().map(|candidate| PoleCandidate {
        frequency_hz: candidate.frequency_hz,
        bandwidth_hz: candidate.bandwidth_hz,
        verdict: candidate.verdict,
    });
    Ok(FrameFormantDiagnostics {
        sample_rate_hz: rate,
        frame_samples: samples.len(),
        lpc_order: found.order,
        formant_ceiling_hz,
        peak_filter: filter.name,
        voiced,
        pitch_confidence: pitch.confidence,
        outcome,
        candidates: PyTuple::new(py, candidates)?.unbind(),
        formants_hz,
    })
}

/// The filter behind `live_lpc_f1_f3_v1`.
fn shipped_peak_filter() -> PeakFilter {
    PeakFilter {
        name: "shipped_v1".to_owned(),
        min_bandwidth_hz: CORE_SHIPPED_PEAK_FILTER.min_bandwidth_hz,
        max_bandwidth_hz: CORE_SHIPPED_PEAK_FILTER.max_bandwidth_hz,
    }
}

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<PeakFilter>()?;
    module.add_class::<PoleCandidate>()?;
    module.add_class::<FrameFormantDiagnostics>()?;
    module.add("SHIPPED_PEAK_FILTER", shipped_peak_filter())?;
    // Experimental, never the live path and never stamped on a record: no floor and an
    // 800 Hz cap, picked from 800, 1200 and 2400 on one klattwerk sweep (2026-11-05);
    // docs/science/resonance-estimators.md has its checks.
    module.add(
        "NARROW_PEAK_FILTER",
        PeakFilter {
            name: "experimental_narrow".to_owned(),
            min_bandwidth_hz: 0.0,
            max_bandwidth_hz: 800.0,
        },
    )?;
    module.add_function(wrap_pyfunction!(inspect_frame_formants, module)?)?;
    Ok(())
}
