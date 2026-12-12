use pyo3::prelude::*;
use vocal_core::{exercise_library, exercise_targets, goal_profiles, presentation};

use crate::transport::wire_error;

#[pyfunction]
fn goal_profile_json(request: &str) -> PyResult<String> {
    goal_profiles::goal_profile_json(request).map_err(wire_error)
}

#[pyfunction]
fn exercise_target_profile_json(request: &str) -> PyResult<String> {
    exercise_targets::exercise_target_profile_json(request).map_err(wire_error)
}

#[pyfunction]
fn exercise_library_json(request: &str) -> PyResult<String> {
    exercise_library::exercise_library_json(request).map_err(wire_error)
}

#[pyfunction]
fn presentation_json(request: &str) -> PyResult<String> {
    presentation::presentation_json(request).map_err(wire_error)
}

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(goal_profile_json, module)?)?;
    module.add_function(wrap_pyfunction!(exercise_target_profile_json, module)?)?;
    module.add_function(wrap_pyfunction!(exercise_library_json, module)?)?;
    module.add_function(wrap_pyfunction!(presentation_json, module)?)?;
    Ok(())
}
