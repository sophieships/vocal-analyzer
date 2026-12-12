//! Stateless acoustic measurements on mono PCM.
use numpy::{AllowTypeChange, PyArrayLike1};
use pyo3::prelude::*;
use pyo3::types::PyDict;

type Samples<'py> = PyArrayLike1<'py, f64, AllowTypeChange>;

// Copy in logical order before releasing the GIL. Pitch contours can be strided.
fn values(samples: Samples<'_>) -> Vec<f64> {
    samples.as_array().iter().copied().collect()
}

#[pyfunction]
fn perturbation<'py>(
    py: Python<'py>,
    samples: Samples<'py>,
    rate: f64,
    f0: Samples<'py>,
    first_s: f64,
    hop_s: f64,
) -> PyResult<Bound<'py, PyDict>> {
    let samples = values(samples);
    let f0 = values(f0);
    let p =
        py.detach(|| vocal_core::perturbation::perturbation(&samples, rate, &f0, first_s, hop_s));
    let result = PyDict::new(py);
    result.set_item("jitter_local_percent", p.jitter_local_percent)?;
    result.set_item("shimmer_local_percent", p.shimmer_local_percent)?;
    Ok(result)
}

#[pyfunction]
fn harmonics<'py>(
    py: Python<'py>,
    samples: Samples<'py>,
    rate: f64,
    f0: f64,
    formants: Vec<f64>,
    bandwidths: Vec<f64>,
) -> PyResult<Bound<'py, PyDict>> {
    let samples = values(samples);
    let h =
        py.detach(|| vocal_core::harmonics::harmonics(&samples, rate, f0, &formants, &bandwidths));
    let result = PyDict::new(py);
    result.set_item("raw_h1_h2_db", h.raw_h1_h2_db)?;
    result.set_item("corrected_h1_h2_db", h.corrected_h1_h2_db)?;
    result.set_item("h1_a3_db", h.h1_a3_db)?;
    result.set_item(
        "raw_h1_h2_suppressed_at_high_f0",
        h.raw_h1_h2_suppressed_at_high_f0,
    )?;
    Ok(result)
}

#[pyfunction(signature = (pcm_16khz, voiced_times, source, source_rate, windows=None))]
fn sibilant_batch<'py>(
    py: Python<'py>,
    pcm_16khz: Samples<'py>,
    voiced_times: Samples<'py>,
    source: Samples<'py>,
    source_rate: f64,
    windows: Option<Samples<'py>>,
) -> PyResult<Bound<'py, PyDict>> {
    let pcm = values(pcm_16khz);
    let voiced = values(voiced_times);
    let source = values(source);
    let windows = windows.map(values).unwrap_or_default();
    let bands = py.detach(|| {
        vocal_core::sibilant_batch::sibilant_batch(&pcm, &voiced, &source, source_rate, &windows)
    });
    let result = PyDict::new(py);
    for (key, band) in ["standard", "wide"].into_iter().zip(bands) {
        let Some(b) = band else {
            result.set_item(key, py.None())?;
            continue;
        };
        let d = PyDict::new(py);
        d.set_item("center_of_gravity_hz", b.moments.center_of_gravity_hz)?;
        d.set_item("spread_hz", b.moments.spread_hz)?;
        d.set_item("skewness", b.moments.skewness)?;
        d.set_item("kurtosis", b.moments.kurtosis)?;
        d.set_item("peak_freq_hz", b.peak_freq_hz)?;
        d.set_item("frame_count", b.frame_count)?;
        d.set_item("segment_count", b.moments.segment_count)?;
        d.set_item("total_duration_s", b.moments.total_duration_s)?;
        result.set_item(key, d)?;
    }
    Ok(result)
}

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(perturbation, module)?)?;
    module.add_function(wrap_pyfunction!(harmonics, module)?)?;
    module.add_function(wrap_pyfunction!(sibilant_batch, module)?)
}
