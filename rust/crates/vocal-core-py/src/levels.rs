//! `vocal_analyzer.realtime.levels` from `vocal_core::levels`.

use numpy::{AllowTypeChange, PyArrayLikeDyn, PyUntypedArrayMethods};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::wrap_pyfunction;
use vocal_core::levels::{self, DBFS_FLOOR_DB, DEFAULT_CLIPPING_THRESHOLD, DEFAULT_SILENCE_RMS};

use crate::value_error;

/// Immediate input level metrics for one frame or packet.
#[pyclass(module = "vocal_analyzer_core", frozen, eq, get_all)]
#[derive(Debug, PartialEq)]
pub struct LevelMetrics {
    sample_count: usize,
    rms: f64,
    peak: f64,
    rms_dbfs: Option<f64>,
    peak_dbfs: Option<f64>,
    clipping_fraction: f64,
    is_silence: bool,
}

impl From<levels::LevelMetrics> for LevelMetrics {
    fn from(metrics: levels::LevelMetrics) -> Self {
        Self {
            sample_count: metrics.sample_count,
            rms: metrics.rms,
            peak: metrics.peak,
            rms_dbfs: metrics.rms_dbfs,
            peak_dbfs: metrics.peak_dbfs,
            clipping_fraction: metrics.clipping_fraction,
            is_silence: metrics.is_silence,
        }
    }
}

/// Convert a 0..1 full-scale amplitude to dBFS, or None for silence.
#[pyfunction]
#[pyo3(signature = (value, *, floor_db = DBFS_FLOOR_DB))]
fn amplitude_to_dbfs(value: f64, floor_db: f64) -> Option<f64> {
    levels::amplitude_to_dbfs(value, floor_db)
}

/// Return realtime-safe level and clipping metrics for mono float samples, cast to
/// float32 as the reference casts them.
#[pyfunction]
#[pyo3(signature = (samples, *, silence_rms = DEFAULT_SILENCE_RMS, clipping_threshold = DEFAULT_CLIPPING_THRESHOLD))]
fn compute_level_metrics(
    samples: PyArrayLikeDyn<'_, f32, AllowTypeChange>,
    silence_rms: f64,
    clipping_threshold: f64,
) -> PyResult<LevelMetrics> {
    levels::validate_level_thresholds(silence_rms, clipping_threshold).map_err(value_error)?;
    if samples.ndim() != 1 {
        return Err(PyValueError::new_err("samples must be a mono 1-D array"));
    }
    let samples: Vec<f32> = samples.as_array().iter().copied().collect();
    levels::compute_level_metrics(&samples, silence_rms, clipping_threshold)
        .map(LevelMetrics::from)
        .map_err(value_error)
}

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<LevelMetrics>()?;
    module.add_function(wrap_pyfunction!(amplitude_to_dbfs, module)?)?;
    module.add_function(wrap_pyfunction!(compute_level_metrics, module)?)?;
    Ok(())
}
