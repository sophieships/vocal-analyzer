//! PyO3 bindings for `vocal_core::prob_pitch`.

use numpy::{AllowTypeChange, PyArrayLikeDyn};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use vocal_core::prob_pitch::{
    self, DEFAULT_PROB_PITCH_CEILING_HZ, DEFAULT_PROB_PITCH_FLOOR_HZ, DEFAULT_PROB_PITCH_HOP_S,
    DEFAULT_PROB_PITCH_LAG_FRAMES, DEFAULT_PROB_PITCH_WINDOW_S, ProbPitchConfig, ProbPitchFrame,
};
use vocal_core::prob_pitch_stream;

use crate::value_error;

fn to_frame_dict<'py>(py: Python<'py>, frame: ProbPitchFrame) -> PyResult<Bound<'py, PyAny>> {
    let dict = pyo3::types::PyDict::new(py);
    dict.set_item("time_s", frame.time_s)?;
    dict.set_item("f0_hz", frame.f0_hz)?;
    dict.set_item("voiced", frame.voiced)?;
    dict.set_item("confidence", frame.confidence)?;
    Ok(dict.into_any())
}

#[allow(clippy::too_many_arguments)]
fn build_config(
    pitch_floor_hz: f64,
    pitch_ceiling_hz: f64,
    hop_s: f64,
    window_s: f64,
    voicing_threshold: Option<f64>,
    voicing_switch_cost: Option<f64>,
    octave_cost_per_oct: Option<f64>,
    nacf_weight: Option<f64>,
    salience_weight: Option<f64>,
) -> ProbPitchConfig {
    let mut cfg = ProbPitchConfig {
        pitch_floor_hz,
        pitch_ceiling_hz,
        hop_s,
        window_s,
        ..ProbPitchConfig::default()
    };
    if let Some(v) = voicing_threshold {
        cfg.voicing_threshold = v;
    }
    if let Some(v) = voicing_switch_cost {
        cfg.voicing_switch_cost = v;
    }
    if let Some(v) = octave_cost_per_oct {
        cfg.octave_cost_per_oct = v;
    }
    if let Some(v) = nacf_weight {
        cfg.nacf_weight = v;
    }
    if let Some(v) = salience_weight {
        cfg.salience_weight = v;
    }
    cfg
}

/// Offline exact Viterbi probabilistic pitch tracker.
#[pyfunction]
#[pyo3(signature = (
    samples,
    sample_rate_hz,
    *,
    pitch_floor_hz = DEFAULT_PROB_PITCH_FLOOR_HZ,
    pitch_ceiling_hz = DEFAULT_PROB_PITCH_CEILING_HZ,
    hop_s = DEFAULT_PROB_PITCH_HOP_S,
    window_s = DEFAULT_PROB_PITCH_WINDOW_S,
    voicing_threshold = None,
    voicing_switch_cost = None,
    octave_cost_per_oct = None,
    nacf_weight = None,
    salience_weight = None,
))]
#[allow(clippy::too_many_arguments)]
fn track_pitch_viterbi<'py>(
    py: Python<'py>,
    samples: PyArrayLikeDyn<'py, f64, AllowTypeChange>,
    sample_rate_hz: i64,
    pitch_floor_hz: f64,
    pitch_ceiling_hz: f64,
    hop_s: f64,
    window_s: f64,
    voicing_threshold: Option<f64>,
    voicing_switch_cost: Option<f64>,
    octave_cost_per_oct: Option<f64>,
    nacf_weight: Option<f64>,
    salience_weight: Option<f64>,
) -> PyResult<Vec<Bound<'py, PyAny>>> {
    let rate = u32::try_from(sample_rate_hz)
        .map_err(|_| PyValueError::new_err("sample_rate_hz must be positive"))?;
    let data: Vec<f64> = samples.as_array().iter().copied().collect();
    drop(samples);
    let cfg = build_config(
        pitch_floor_hz,
        pitch_ceiling_hz,
        hop_s,
        window_s,
        voicing_threshold,
        voicing_switch_cost,
        octave_cost_per_oct,
        nacf_weight,
        salience_weight,
    );
    let frames = py
        .detach(|| prob_pitch::track_pitch_viterbi(data, rate, &cfg))
        .map_err(value_error)?;
    frames.into_iter().map(|f| to_frame_dict(py, f)).collect()
}

/// Streaming fixed-lag Viterbi pitch smoother.
#[pyclass(module = "vocal_analyzer_core")]
#[derive(Debug)]
struct FixedLagPitchSmoother {
    inner: prob_pitch_stream::FixedLagPitchSmoother,
}

#[pymethods]
impl FixedLagPitchSmoother {
    #[new]
    #[pyo3(signature = (
        sample_rate_hz,
        *,
        lag_frames = DEFAULT_PROB_PITCH_LAG_FRAMES,
        pitch_floor_hz = DEFAULT_PROB_PITCH_FLOOR_HZ,
        pitch_ceiling_hz = DEFAULT_PROB_PITCH_CEILING_HZ,
        hop_s = DEFAULT_PROB_PITCH_HOP_S,
        window_s = DEFAULT_PROB_PITCH_WINDOW_S,
        voicing_threshold = None,
        voicing_switch_cost = None,
        octave_cost_per_oct = None,
        nacf_weight = None,
        salience_weight = None,
    ))]
    #[allow(clippy::too_many_arguments)]
    fn new(
        sample_rate_hz: i64,
        lag_frames: usize,
        pitch_floor_hz: f64,
        pitch_ceiling_hz: f64,
        hop_s: f64,
        window_s: f64,
        voicing_threshold: Option<f64>,
        voicing_switch_cost: Option<f64>,
        octave_cost_per_oct: Option<f64>,
        nacf_weight: Option<f64>,
        salience_weight: Option<f64>,
    ) -> PyResult<Self> {
        let rate = u32::try_from(sample_rate_hz)
            .map_err(|_| PyValueError::new_err("sample_rate_hz must be positive"))?;
        let cfg = build_config(
            pitch_floor_hz,
            pitch_ceiling_hz,
            hop_s,
            window_s,
            voicing_threshold,
            voicing_switch_cost,
            octave_cost_per_oct,
            nacf_weight,
            salience_weight,
        );
        let inner = prob_pitch_stream::FixedLagPitchSmoother::new(rate, cfg, lag_frames)
            .map_err(value_error)?;
        Ok(Self { inner })
    }

    fn push_samples<'py>(
        &mut self,
        py: Python<'py>,
        samples: PyArrayLikeDyn<'py, f64, AllowTypeChange>,
    ) -> PyResult<Vec<Bound<'py, PyAny>>> {
        let data: Vec<f64> = samples.as_array().iter().copied().collect();
        let frames = self.inner.push_samples(&data).map_err(value_error)?;
        frames.into_iter().map(|f| to_frame_dict(py, f)).collect()
    }

    fn flush<'py>(&mut self, py: Python<'py>) -> PyResult<Vec<Bound<'py, PyAny>>> {
        let frames = self.inner.flush();
        frames.into_iter().map(|f| to_frame_dict(py, f)).collect()
    }

    fn reset(&mut self) {
        self.inner.reset();
    }
}

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(track_pitch_viterbi, module)?)?;
    module.add_class::<FixedLagPitchSmoother>()?;
    Ok(())
}
