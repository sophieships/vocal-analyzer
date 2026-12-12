//! Mono recording measures. Copy NumPy input so the frame loops release the GIL.

use numpy::{AllowTypeChange, IntoPyArray, PyArrayLike1};
use pyo3::prelude::*;
use pyo3::types::PyDict;
use vocal_core::hnr;

type Samples<'py> = PyArrayLike1<'py, f64, AllowTypeChange>;

#[pyfunction]
#[pyo3(signature = (samples, sample_rate_hz, *, min_pitch = 75.0))]
fn hnr_db(
    py: Python<'_>,
    samples: Samples<'_>,
    sample_rate_hz: u32,
    min_pitch: f64,
) -> Option<f64> {
    let owned: Vec<f64> = samples.as_array().iter().copied().collect();
    py.detach(|| hnr::hnr_db(&owned, sample_rate_hz, min_pitch))
}

#[pyfunction]
#[pyo3(signature = (samples, sample_rate_hz, *, min_pitch = 75.0))]
fn intensity<'py>(
    py: Python<'py>,
    samples: Samples<'py>,
    sample_rate_hz: u32,
    min_pitch: f64,
) -> PyResult<Bound<'py, PyDict>> {
    let owned: Vec<f64> = samples.as_array().iter().copied().collect();
    let result = py.detach(|| vocal_core::intensity::intensity(&owned, sample_rate_hz, min_pitch));
    let out = PyDict::new(py);
    out.set_item("mean_db", result.mean_db)?;
    out.set_item("first_time_s", result.first_time_s)?;
    out.set_item("step_s", result.step_s)?;
    out.set_item("values_db", result.values_db.into_pyarray(py))?;
    Ok(out)
}

#[pyfunction]
fn ltas<'py>(
    py: Python<'py>,
    samples: Samples<'py>,
    sample_rate_hz: u32,
) -> PyResult<Option<Bound<'py, PyDict>>> {
    let owned: Vec<f64> = samples.as_array().iter().copied().collect();
    let Some(result) = py.detach(|| vocal_core::ltas::ltas(&owned, sample_rate_hz)) else {
        return Ok(None);
    };
    let out = PyDict::new(py);
    out.set_item("alpha_ratio_db", result.alpha_ratio_db)?;
    out.set_item("hammarberg_index_db", result.hammarberg_index_db)?;
    out.set_item(
        "spectral_slope_db_per_oct",
        result.spectral_slope_db_per_oct,
    )?;
    out.set_item("band_power", result.band_power.into_pyarray(py))?;
    Ok(Some(out))
}

#[pyfunction]
#[pyo3(signature = (request, samples=None))]
fn saved_stage2_json(
    py: Python<'_>,
    request: &str,
    samples: Option<Samples<'_>>,
) -> PyResult<String> {
    let pcm: Vec<_> = samples
        .map(|s| s.as_array().iter().copied().collect())
        .unwrap_or_default();
    py.detach(|| vocal_core::saved_stage2::saved_stage2_json(request, &pcm))
        .map_err(crate::transport::wire_error)
}

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(saved_stage2_json, module)?)?;
    module.add_function(wrap_pyfunction!(hnr_db, module)?)?;
    module.add_function(wrap_pyfunction!(intensity, module)?)?;
    module.add_function(wrap_pyfunction!(ltas, module)?)?;
    Ok(())
}
