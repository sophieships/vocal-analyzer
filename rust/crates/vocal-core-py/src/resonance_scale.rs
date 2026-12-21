//! Python bindings for the `vocal_core::resonance_scale` kernel (for parity testing).

use numpy::{AllowTypeChange, IntoPyArray, PyArray1, PyArray2, PyArrayLike1, PyArrayMethods};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use vocal_core::resonance_scale::{
    N_BINS, NUM_SHIFTS, TEMPLATE_COUNT, curve_shape, decode_packaged_templates,
    extract_harmonic_frame, single_frame_costs,
};

type FrameCosts2D<'py> = (Bound<'py, PyArray2<f64>>, Bound<'py, PyArray2<u8>>);
type FrameCosts1D<'py> = (Bound<'py, PyArray1<f64>>, Bound<'py, PyArray1<u8>>);

#[pyfunction]
fn resonance_scale_templates<'py>(py: Python<'py>) -> PyResult<Bound<'py, PyArray2<f32>>> {
    let flat = decode_packaged_templates().map_err(crate::value_error)?;
    let arr = flat.into_pyarray(py);
    arr.reshape([TEMPLATE_COUNT, N_BINS])
}

#[pyfunction]
#[pyo3(signature = (samples, rate, f0_hz, times_s))]
fn resonance_scale_frame_costs<'py>(
    py: Python<'py>,
    samples: PyArrayLike1<'py, f64, AllowTypeChange>,
    rate: f64,
    f0_hz: PyArrayLike1<'py, f64, AllowTypeChange>,
    times_s: PyArrayLike1<'py, f64, AllowTypeChange>,
) -> PyResult<FrameCosts2D<'py>> {
    let samples: Vec<f64> = samples.as_array().iter().copied().collect();
    let f0_vec: Vec<f64> = f0_hz.as_array().iter().copied().collect();
    let times_vec: Vec<f64> = times_s.as_array().iter().copied().collect();
    if f0_vec.len() != times_vec.len() {
        return Err(PyValueError::new_err(
            "f0_hz and times_s must have the same length",
        ));
    }
    let templates = decode_packaged_templates().map_err(crate::value_error)?;
    let mut costs = Vec::with_capacity(f0_vec.len() * NUM_SHIFTS);
    let mut best = Vec::with_capacity(f0_vec.len() * NUM_SHIFTS);
    let mut count = 0usize;
    for (&f0, &t) in f0_vec.iter().zip(times_vec.iter()) {
        if !t.is_finite() || !rate.is_finite() {
            continue;
        }
        let center = (t * rate).round_ties_even();
        if !center.is_finite() || center < 0.0 || center >= samples.len() as f64 {
            continue;
        }
        let Some(frame) = extract_harmonic_frame(&samples, rate, center as usize, f0) else {
            continue;
        };
        let (c, b) = single_frame_costs(&frame, &templates).map_err(crate::value_error)?;
        costs.extend_from_slice(&c);
        best.extend_from_slice(&b);
        count += 1;
    }
    let costs_arr = costs.into_pyarray(py).reshape([count, NUM_SHIFTS])?;
    let best_arr = best.into_pyarray(py).reshape([count, NUM_SHIFTS])?;
    Ok((costs_arr, best_arr))
}

#[pyfunction]
fn resonance_scale_curve_shape(
    curve: PyArrayLike1<'_, f64, AllowTypeChange>,
) -> PyResult<(f64, f64, Option<usize>)> {
    let values: Vec<f64> = curve.as_array().iter().copied().collect();
    let shape =
        curve_shape(&values).ok_or_else(|| PyValueError::new_err("curve must not be empty"))?;
    Ok((shape.margin, shape.depth, shape.competitor))
}

#[pyfunction]
fn resonance_scale_single_frame_costs<'py>(
    py: Python<'py>,
    samples: PyArrayLike1<'py, f64, AllowTypeChange>,
    rate: f64,
    center: usize,
    f0_hz: f64,
) -> PyResult<Option<FrameCosts1D<'py>>> {
    let samples: Vec<f64> = samples.as_array().iter().copied().collect();
    let Some(frame) = extract_harmonic_frame(&samples, rate, center, f0_hz) else {
        return Ok(None);
    };
    let templates = decode_packaged_templates().map_err(crate::value_error)?;
    let (costs, best) = single_frame_costs(&frame, &templates).map_err(crate::value_error)?;
    Ok(Some((
        costs.to_vec().into_pyarray(py),
        best.to_vec().into_pyarray(py),
    )))
}

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(resonance_scale_templates, module)?)?;
    module.add_function(wrap_pyfunction!(resonance_scale_frame_costs, module)?)?;
    module.add_function(wrap_pyfunction!(resonance_scale_curve_shape, module)?)?;
    module.add_function(wrap_pyfunction!(
        resonance_scale_single_frame_costs,
        module
    )?)?;
    Ok(())
}
