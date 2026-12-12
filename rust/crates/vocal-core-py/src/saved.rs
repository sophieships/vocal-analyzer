use crate::value_error;
use numpy::{AllowTypeChange, IntoPyArray, PyArray2, PyArrayLike1, PyArrayMethods};
use pyo3::prelude::*;

type Input<'py> = PyArrayLike1<'py, f64, AllowTypeChange>;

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
    let pcm = owned(&samples);
    drop(samples);
    let frames = py
        .detach(move || {
            vocal_core::burg::track(&pcm, sample_rate, max_formant_hz, max_num_formants)
        })
        .map_err(value_error)?;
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
