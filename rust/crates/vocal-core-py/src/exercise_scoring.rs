//! `vocal_analyzer.exercises.scoring` from `vocal_core::exercise_scoring`.

use pyo3::prelude::*;
use pyo3::wrap_pyfunction;
use vocal_core::exercise_scoring::{
    self, ErrorUnit, ExerciseDefinition, ExerciseFrame, ExerciseKind, ExerciseMetric,
    ExerciseTargetPoint,
};

use crate::{Reasons, value_error};

/// Per-packet exercise target adherence.
#[pyclass(module = "vocal_analyzer_core", frozen, eq, get_all)]
#[derive(Debug, PartialEq)]
struct ExerciseFrameScore {
    schema_version: &'static str,
    exercise_id: String,
    timestamp_s: f64,
    metric: &'static str,
    target_value: Option<f64>,
    observed_value: Option<f64>,
    error: Option<f64>,
    error_unit: &'static str,
    reason: Option<&'static str>,
    within_target: bool,
    score: f64,
    reasons: Reasons,
}

impl From<exercise_scoring::ExerciseFrameScore> for ExerciseFrameScore {
    fn from(score: exercise_scoring::ExerciseFrameScore) -> Self {
        Self {
            schema_version: score.schema_version,
            exercise_id: score.exercise_id,
            timestamp_s: score.timestamp_s,
            metric: score.metric,
            target_value: score.target_value,
            observed_value: score.observed_value,
            error: score.error,
            error_unit: score.error_unit,
            reason: score.reason,
            within_target: score.within_target,
            score: score.score,
            reasons: Reasons(score.reasons),
        }
    }
}

/// The scored fields of a `vocal_analyzer.exercises.models.ExerciseDefinition`; targets
/// that fail `check_targets` raise `ValueError`.
fn definition(exercise: &Bound<'_, PyAny>) -> PyResult<ExerciseDefinition> {
    let name = |attribute: &str| exercise.getattr(attribute)?.extract::<String>();
    let targets = exercise
        .getattr("targets")?
        .try_iter()?
        .map(|point| {
            let point = point?;
            Ok(ExerciseTargetPoint {
                time_s: point.getattr("time_s")?.extract()?,
                value: point.getattr("value")?.extract()?,
            })
        })
        .collect::<PyResult<Vec<_>>>()?;
    let duration_s = exercise.getattr("duration_s")?.extract()?;
    let scoring_enabled = exercise.getattr("scoring_enabled")?.extract()?;
    exercise_scoring::check_targets(&targets, scoring_enabled, duration_s).map_err(value_error)?;
    Ok(ExerciseDefinition {
        id: name("id")?,
        kind: ExerciseKind::from_name(&name("kind")?).map_err(value_error)?,
        metric: ExerciseMetric::from_name(&name("metric")?).map_err(value_error)?,
        duration_s,
        tolerance: exercise.getattr("tolerance")?.extract()?,
        targets,
        scoring_enabled,
        tolerance_unit: ErrorUnit::from_name(&name("tolerance_unit")?).map_err(value_error)?,
    })
}

/// Interpolate the target value, looping after the exercise duration; None without targets.
#[pyfunction]
fn target_value_at(exercise: &Bound<'_, PyAny>, timestamp_s: f64) -> PyResult<Option<f64>> {
    Ok(exercise_scoring::target_value_at(
        &definition(exercise)?,
        timestamp_s,
    ))
}

/// Score one realtime packet against an exercise target.
#[pyfunction]
#[pyo3(signature = (
    exercise,
    *,
    timestamp_s,
    voiced,
    pitch_ambiguous = false,
    f0_hz = None,
    formant_dispersion_hz = None,
))]
fn score_exercise_frame(
    exercise: &Bound<'_, PyAny>,
    timestamp_s: f64,
    voiced: bool,
    pitch_ambiguous: bool,
    f0_hz: Option<f64>,
    formant_dispersion_hz: Option<f64>,
) -> PyResult<ExerciseFrameScore> {
    let frame = ExerciseFrame {
        timestamp_s,
        voiced,
        pitch_ambiguous,
        f0_hz,
        formant_dispersion_hz,
    };
    Ok(exercise_scoring::score_exercise_frame(&definition(exercise)?, &frame).into())
}

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<ExerciseFrameScore>()?;
    module.add_function(wrap_pyfunction!(target_value_at, module)?)?;
    module.add_function(wrap_pyfunction!(score_exercise_frame, module)?)?;
    Ok(())
}
