//! The wire form of `RealtimeConfig`, from `vocal_core::config`.

use pyo3::prelude::*;
use pyo3::wrap_pyfunction;
use vocal_core::config::AnalyzerConfig;

use crate::transport::wire_error;

/// `json.dumps(RealtimeConfig.from_dict(json.loads(config_json)).to_dict())`.
#[pyfunction]
fn normalize_realtime_config(config_json: &str) -> PyResult<String> {
    let config = AnalyzerConfig::from_json(config_json).map_err(wire_error)?;
    config.to_wire().dump(true).map_err(wire_error)
}

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(normalize_realtime_config, module)?)?;
    Ok(())
}
