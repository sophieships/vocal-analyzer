use pyo3::prelude::*;
use vocal_core::goal_profiles;

use crate::transport::wire_error;

#[pyfunction]
fn goal_profile_json(request: &str) -> PyResult<String> {
    goal_profiles::goal_profile_json(request).map_err(wire_error)
}

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(goal_profile_json, module)?)?;
    Ok(())
}
