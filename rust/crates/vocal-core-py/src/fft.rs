//! `np.fft.rfft` and `np.fft.irfft` from `vocal_core::fft`.

use numpy::{
    AllowTypeChange, Complex64, IntoPyArray, PyArray1, PyArrayLikeDyn, PyReadonlyArrayDyn,
};
use pyo3::prelude::*;
use pyo3::wrap_pyfunction;
use vocal_core::fft::{self, Complex};

use crate::value_error;

/// `np.fft.rfft(a, n=None)` of a float64 array.
#[pyfunction]
#[pyo3(signature = (a, n = None))]
fn rfft<'py>(
    py: Python<'py>,
    a: PyArrayLikeDyn<'py, f64, AllowTypeChange>,
    n: Option<usize>,
) -> PyResult<Bound<'py, PyArray1<Complex64>>> {
    let samples: Vec<f64> = a.as_array().iter().copied().collect();
    let spectrum = fft::rfft(&samples, n.unwrap_or(samples.len())).map_err(value_error)?;
    let spectrum: Vec<Complex64> = spectrum
        .iter()
        .map(|value| Complex64::new(value.re, value.im))
        .collect();
    Ok(spectrum.into_pyarray(py))
}

/// `np.fft.irfft(a, n=None)` of a complex128 ndarray; `n` defaults to `2 * (len(a) - 1)`.
#[pyfunction]
#[pyo3(signature = (a, n = None))]
fn irfft<'py>(
    py: Python<'py>,
    a: PyReadonlyArrayDyn<'py, Complex64>,
    n: Option<usize>,
) -> PyResult<Bound<'py, PyArray1<f64>>> {
    let spectrum: Vec<Complex> = a
        .as_array()
        .iter()
        .map(|value| Complex::new(value.re, value.im))
        .collect();
    let n = n.unwrap_or(2 * spectrum.len().saturating_sub(1));
    Ok(fft::irfft(&spectrum, n)
        .map_err(value_error)?
        .into_pyarray(py))
}

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(rfft, module)?)?;
    module.add_function(wrap_pyfunction!(irfft, module)?)?;
    Ok(())
}
