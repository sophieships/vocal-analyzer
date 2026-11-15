//! NumPy's reductions, windows and roundings from `vocal_core::numeric` and
//! `vocal_core::rounding`, under the NumPy and Python names.

use numpy::{AllowTypeChange, IntoPyArray, PyArray1, PyArrayLikeDyn};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::{IntoPyObjectExt, wrap_pyfunction};
use vocal_core::{numeric, rounding};

use crate::value_error;

type Values<'py> = PyArrayLikeDyn<'py, f64, AllowTypeChange>;

fn flat(values: &Values<'_>) -> Vec<f64> {
    values.as_array().iter().copied().collect()
}

/// `np.mean` of a float64 array.
#[pyfunction]
fn mean(values: Values<'_>) -> f64 {
    numeric::mean(&flat(&values))
}

/// `np.std` of a float64 array, `ddof=0`.
#[pyfunction]
#[pyo3(name = "std")]
fn standard_deviation(values: Values<'_>) -> f64 {
    numeric::std(&flat(&values))
}

/// `np.median` of a float64 array.
#[pyfunction]
fn median(values: Values<'_>) -> f64 {
    numeric::median(&flat(&values))
}

/// `np.percentile(a, q)` with the default `linear` method.
#[pyfunction]
fn percentile<'py>(
    py: Python<'py>,
    a: Values<'py>,
    q: Values<'py>,
) -> PyResult<Bound<'py, PyArray1<f64>>> {
    let result = numeric::percentile(&flat(&a), &flat(&q)).map_err(value_error)?;
    Ok(result.into_pyarray(py))
}

/// `np.hanning(M)`.
#[pyfunction]
#[pyo3(name = "hanning", signature = (M))]
#[allow(non_snake_case)]
fn hanning_window(py: Python<'_>, M: usize) -> Bound<'_, PyArray1<f64>> {
    numeric::hanning(M).into_pyarray(py)
}

/// `np.hamming(M)`.
#[pyfunction]
#[pyo3(name = "hamming", signature = (M))]
#[allow(non_snake_case)]
fn hamming_window(py: Python<'_>, M: usize) -> Bound<'_, PyArray1<f64>> {
    numeric::hamming(M).into_pyarray(py)
}

/// `np.fft.rfftfreq(n, d)`.
#[pyfunction]
#[pyo3(signature = (n, d = 1.0))]
fn rfftfreq(py: Python<'_>, n: usize, d: f64) -> Bound<'_, PyArray1<f64>> {
    numeric::rfftfreq(n, d).into_pyarray(py)
}

/// `np.polyfit(x, y, deg)` for `deg=1`, as `[slope, intercept]`.
#[pyfunction]
fn polyfit<'py>(
    py: Python<'py>,
    x: Values<'py>,
    y: Values<'py>,
    deg: i64,
) -> PyResult<Bound<'py, PyArray1<f64>>> {
    if deg != 1 {
        return Err(PyValueError::new_err("only deg=1 is ported"));
    }
    let (slope, intercept) = numeric::polyfit_linear(&flat(&x), &flat(&y)).map_err(value_error)?;
    Ok(vec![slope, intercept].into_pyarray(py))
}

/// Python's builtin `round(number, ndigits=None)` on a float: an int without digits.
#[pyfunction]
#[pyo3(name = "round", signature = (number, ndigits = None))]
fn python_round(py: Python<'_>, number: f64, ndigits: Option<i64>) -> PyResult<Py<PyAny>> {
    match ndigits {
        None => rounding::round_to_int(number)
            .map_err(value_error)?
            .into_py_any(py),
        Some(digits) => {
            let digits = u32::try_from(digits)
                .map_err(|_| PyValueError::new_err("negative ndigits are not ported"))?;
            rounding::python_round(number, digits).into_py_any(py)
        }
    }
}

/// `np.round(a, decimals)` on a float64 scalar, which `np.float64.__round__` calls.
#[pyfunction]
#[pyo3(signature = (a, decimals = 0))]
fn numpy_round(a: f64, decimals: i32) -> f64 {
    rounding::numpy_round(a, decimals)
}

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(mean, module)?)?;
    module.add_function(wrap_pyfunction!(standard_deviation, module)?)?;
    module.add_function(wrap_pyfunction!(median, module)?)?;
    module.add_function(wrap_pyfunction!(percentile, module)?)?;
    module.add_function(wrap_pyfunction!(hanning_window, module)?)?;
    module.add_function(wrap_pyfunction!(hamming_window, module)?)?;
    module.add_function(wrap_pyfunction!(rfftfreq, module)?)?;
    module.add_function(wrap_pyfunction!(polyfit, module)?)?;
    module.add_function(wrap_pyfunction!(python_round, module)?)?;
    module.add_function(wrap_pyfunction!(numpy_round, module)?)?;
    Ok(())
}
