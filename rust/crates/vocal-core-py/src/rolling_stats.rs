//! `vocal_analyzer.realtime.rolling_stats` from `vocal_core::rolling_stats`.

use numpy::{AllowTypeChange, PyArrayLike1};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::wrap_pyfunction;
use vocal_core::pitch::{PITCH_PREVIEW_SOURCE, PitchEstimate};
use vocal_core::rolling_stats::{self, DEFAULT_MIN_VOICED_FRAMES};

use crate::{Reasons, value_error};

/// Trailing-window pitch distribution and voicing statistics.
#[pyclass(module = "vocal_analyzer_core", frozen, eq, get_all)]
#[derive(Debug, PartialEq)]
struct RealtimeRollingMetrics {
    window_duration_s: f64,
    confidence: &'static str,
    reasons: Reasons,
    median_f0_hz: Option<f64>,
    p5_f0_hz: Option<f64>,
    p25_f0_hz: Option<f64>,
    p75_f0_hz: Option<f64>,
    p95_f0_hz: Option<f64>,
    iqr_f0_hz: Option<f64>,
    std_dev_semitones: Option<f64>,
    pitch_dynamism_quotient: Option<f64>,
    percentage_voiced: Option<f64>,
}

impl From<rolling_stats::RealtimeRollingMetrics> for RealtimeRollingMetrics {
    fn from(metrics: rolling_stats::RealtimeRollingMetrics) -> Self {
        Self {
            window_duration_s: metrics.window_duration_s,
            confidence: metrics.confidence,
            reasons: Reasons(metrics.reasons),
            median_f0_hz: metrics.median_f0_hz,
            p5_f0_hz: metrics.p5_f0_hz,
            p25_f0_hz: metrics.p25_f0_hz,
            p75_f0_hz: metrics.p75_f0_hz,
            p95_f0_hz: metrics.p95_f0_hz,
            iqr_f0_hz: metrics.iqr_f0_hz,
            std_dev_semitones: metrics.std_dev_semitones,
            pitch_dynamism_quotient: metrics.pitch_dynamism_quotient,
            percentage_voiced: metrics.percentage_voiced,
        }
    }
}

/// Rolling-window pitch statistics.
#[pyclass(module = "vocal_analyzer_core")]
#[derive(Debug)]
struct RollingPitchStats {
    inner: rolling_stats::RollingPitchStats,
}

#[pymethods]
impl RollingPitchStats {
    #[new]
    #[pyo3(signature = (*, window_duration_s, min_voiced_frames = DEFAULT_MIN_VOICED_FRAMES as i64))]
    fn new(window_duration_s: f64, min_voiced_frames: i64) -> PyResult<Self> {
        let min_voiced_frames = usize::try_from(min_voiced_frames)
            .map_err(|_| PyValueError::new_err("min_voiced_frames must be a positive integer"))?;
        rolling_stats::RollingPitchStats::new(window_duration_s, min_voiced_frames)
            .map(|inner| Self { inner })
            .map_err(value_error)
    }

    #[getter]
    fn window_duration_s(&self) -> f64 {
        self.inner.window_duration_s()
    }

    #[getter]
    fn min_voiced_frames(&self) -> usize {
        self.inner.min_voiced_frames()
    }

    #[getter]
    fn rolling_frame_count(&self) -> usize {
        self.inner.rolling_frame_count()
    }

    /// Add one preview pitch estimate (a `PitchEstimate` of either implementation) at a
    /// monotonic frame timestamp.
    fn add(&mut self, timestamp_s: f64, estimate: &Bound<'_, PyAny>) -> PyResult<()> {
        let estimate = PitchEstimate {
            f0_hz: estimate.getattr("f0_hz")?.extract()?,
            confidence: estimate.getattr("confidence")?.extract()?,
            voiced: estimate.getattr("voiced")?.is_truthy()?,
            window_duration_s: estimate.getattr("window_duration_s")?.extract()?,
            source: PITCH_PREVIEW_SOURCE,
            prior_override: estimate.getattr("prior_override")?.is_truthy()?,
        };
        self.inner.add(timestamp_s, &estimate).map_err(value_error)
    }

    /// Stats for the frames inside the trailing window.
    fn rolling_metrics(&self) -> RealtimeRollingMetrics {
        self.inner.rolling_metrics().into()
    }
}

/// `_std_dev_semitones`: the unrounded standard deviation in semitones from the median.
#[pyfunction]
fn std_dev_semitones(voiced_values: PyArrayLike1<'_, f64, AllowTypeChange>) -> PyResult<f64> {
    Ok(rolling_stats::std_dev_semitones(voiced_values.as_slice()?))
}

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<RealtimeRollingMetrics>()?;
    module.add_class::<RollingPitchStats>()?;
    module.add_function(wrap_pyfunction!(std_dev_semitones, module)?)?;
    Ok(())
}
