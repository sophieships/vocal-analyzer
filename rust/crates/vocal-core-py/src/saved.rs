use crate::value_error;
use numpy::{AllowTypeChange, IntoPyArray, PyArray2, PyArrayLike1, PyArrayMethods};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use vocal_core::saved::{formants::Score, measure, preprocess_saved_audio};

type Input<'py> = PyArrayLike1<'py, f64, AllowTypeChange>;

fn incomplete_block() -> PyErr {
    PyValueError::new_err("expected a complete block of finite PCM")
}

// Copy before releasing the GIL so another Python thread cannot mutate PCM mid-analysis.
fn owned(input: &Input<'_>) -> Vec<f64> {
    match input.as_slice() {
        Ok(x) => x.to_vec(),
        Err(_) => input.as_array().to_vec(),
    }
}

/// Columns: time_s, F1–F5 and BW1–BW5 in Hz, zero for a missing pair.
#[pyfunction]
#[pyo3(signature = (samples, sample_rate, max_formant_hz=5500, max_num_formants=5))]
pub fn burg_formants<'py>(
    py: Python<'py>,
    samples: Input<'py>,
    sample_rate: u32,
    max_formant_hz: u32,
    max_num_formants: usize,
) -> PyResult<Bound<'py, PyArray2<f64>>> {
    let len = samples.as_array().len();
    let mut plan = vocal_core::burg::Plan::new(len, sample_rate, max_formant_hz, max_num_formants)
        .map_err(value_error)?;
    let mut frames = Vec::new();
    while let Some(range) = plan.input() {
        // Keep NumPy views local to each block while the GIL is held.
        let x = samples.as_array();
        if range.start > range.end || range.end > x.len() {
            return Err(incomplete_block());
        }
        let block = x.slice_axis(numpy::ndarray::Axis(0), range.into()).to_vec();
        py.detach(|| plan.append(&block, &mut frames))
            .map_err(value_error)?;
    }
    let n = frames.len();
    frames.into_flattened().into_pyarray(py).reshape([n, 11])
}

#[pyfunction]
pub fn resonance_scale_batch<'py>(
    py: Python<'py>,
    samples: Input<'py>,
    sample_rate: u32,
    pitch_times_s: Input<'py>,
    pitch_f0_hz: Input<'py>,
) -> PyResult<Bound<'py, PyAny>> {
    use pyo3::types::IntoPyDict;
    use vocal_core::resonance_scale_batch::{Estimate, measure};
    let pcm = owned(&samples);
    let times = owned(&pitch_times_s);
    let f0 = owned(&pitch_f0_hz);
    drop((samples, pitch_times_s, pitch_f0_hz));
    match py
        .detach(move || measure(&pcm, sample_rate, &times, &f0))
        .map_err(value_error)?
    {
        Estimate::Measured(fields) => Ok(fields.into_py_dict(py)?.into_any()),
        Estimate::Withheld(reason) => Ok(reason.into_pyobject(py)?.into_any()),
    }
}

#[pyfunction]
pub fn saved_measure<'py>(
    py: Python<'py>,
    name: &str,
    x: Input<'py>,
    y: Input<'py>,
    args: Input<'py>,
) -> PyResult<Bound<'py, numpy::PyArray1<f64>>> {
    let out = measure(name, x.as_slice()?, y.as_slice()?, args.as_slice()?);
    Ok(out.map_err(value_error)?.into_pyarray(py))
}

#[pyfunction(name = "preprocess_saved_audio",signature=(samples,rate,enabled,minimum_s=1.0))]
pub fn preprocess<'py>(
    py: Python<'py>,
    samples: Input<'py>,
    rate: u32,
    enabled: bool,
    minimum_s: f64,
) -> PyResult<Bound<'py, numpy::PyArray1<f64>>> {
    let x = samples.as_slice()?;
    let mut plan =
        preprocess_saved_audio(x.len(), rate, enabled, minimum_s).map_err(value_error)?;
    while let Some(range) = plan.input() {
        let block = x.get(range).ok_or_else(incomplete_block)?;
        plan.append(block).map_err(value_error)?;
    }
    Ok(plan.finish().map_err(value_error)?.into_pyarray(py))
}

#[pyfunction]
pub fn score_ceiling<'py>(
    py: Python<'py>,
    samples: Input<'py>,
    rate: u32,
    ceiling: u32,
    count: usize,
    times: Input<'py>,
) -> PyResult<Bound<'py, numpy::PyArray1<f64>>> {
    let len = samples.as_slice()?.len();
    let mut plan = Score::new(len, rate, ceiling, count, owned(&times)).map_err(value_error)?;
    while let Some(range) = plan.input() {
        let block = samples
            .as_slice()?
            .get(range)
            .ok_or_else(incomplete_block)?
            .to_vec();
        py.detach(|| plan.append(&block)).map_err(value_error)?;
    }
    Ok(plan.finish().map_err(value_error)?.into_pyarray(py))
}
