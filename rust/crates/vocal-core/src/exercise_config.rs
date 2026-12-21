//! An exercise definition from its wire form, and its normalized wire form.
//!
//! Port of `ExerciseDefinition.from_dict`, `__post_init__` and `to_dict`
//! (`src/vocal_analyzer/exercises/models.py`), with the reference's checks in its order and
//! its messages. Unknown top-level keys are ignored, as the reference ignores them;
//! `summary`, `cue` and `stage_kind` go through Python's `str()`.

use crate::exercise_parsing::{
    Result, array, boolean, fail, finite, has_duplicate, mapping, one_of, py_str, string,
};
use crate::exercise_scoring::{
    ErrorUnit, ExerciseDefinition, ExerciseKind, ExerciseMetric, ExerciseTargetPoint, check_targets,
};
use crate::json::{Json, WireError, object};
use crate::segments::{Segment, SegmentSequence, sequence};

/// The validated exercise: the scored fields B2's scorer reads, and the rest of the
/// definition, which only `to_wire` reads.
#[derive(Debug, Clone, PartialEq)]
pub struct ExerciseConfig {
    pub definition: ExerciseDefinition,
    pub title: String,
    pub summary: String,
    pub cue: String,
    pub guardrail: Option<&'static str>,
    pub stage_kind: &'static str,
    pub sequences: Vec<SegmentSequence>,
    pub syllable_points: Vec<ExerciseTargetPoint>,
}

/// `ExerciseTargetPoint.from_dict` and its `__post_init__`.
fn target_point(data: &Json, field: &str) -> Result<ExerciseTargetPoint> {
    mapping(data, &["time_s", "value"], field)?;
    let time_s = finite(&format!("{field}.time_s"), data.get("time_s"))?;
    let value = finite(&format!("{field}.value"), data.get("value"))?;
    if time_s < 0.0 {
        return fail("time_s must be non-negative");
    }
    if value <= 0.0 {
        return fail("value must be positive");
    }
    Ok(ExerciseTargetPoint { time_s, value })
}

impl ExerciseConfig {
    /// `ExerciseDefinition.from_dict(data)` for an object `data`.
    ///
    /// # Errors
    /// Rejects malformed fields, unsupported exercise settings and inconsistent targets.
    pub fn from_wire(data: &Json) -> Result<Self> {
        let Some(Json::Array(raw_targets)) = data.get("targets") else {
            return fail("targets must be an array");
        };
        let schema_version = string(data, "schema_version")?;
        let id = string(data, "id")?;
        let title = string(data, "title")?;
        let kind = string(data, "kind")?;
        let metric = string(data, "metric")?;
        let duration_s = finite("duration_s", data.get("duration_s"))?;
        let tolerance = finite("tolerance", data.get("tolerance"))?;
        let mut targets = raw_targets
            .iter()
            .map(|row| target_point(row, "targets"))
            .collect::<Result<Vec<_>>>()?;
        let tolerance_unit = data.get("tolerance_unit");
        let sequences = array(data, "sequences")?
            .iter()
            .enumerate()
            .map(|(index, row)| sequence(row, &format!("sequences[{index}]")))
            .collect::<Result<Vec<_>>>()?;
        let syllable_points = array(data, "syllable_points")?
            .iter()
            .map(|row| target_point(row, "syllable_points"))
            .collect::<Result<Vec<_>>>()?;
        let scoring = data.get("scoring_enabled");
        let scoring_enabled = boolean("scoring_enabled", scoring.or(Some(&Json::Bool(true))))?;
        let text = |key: &str, default: &str| data.get(key).map_or(default.to_owned(), py_str);
        let (summary, cue, stage_kind) = (
            text("summary", ""),
            text("cue", ""),
            text("stage_kind", "drill"),
        );

        // __post_init__, in its order.
        if schema_version != "exercise-definition-v2" {
            return fail("schema_version must be 'exercise-definition-v2'");
        }
        let guardrail = match data.get("guardrail") {
            None | Some(Json::Null) => None,
            Some(Json::Str(name))
                if name == "pitch_band"
                    && metric == "formant_dispersion_hz"
                    && !scoring_enabled =>
            {
                Some("pitch_band")
            }
            _ => return fail("a pitch guardrail requires an unscored resonance cue"),
        };
        let kind = ExerciseKind::from_name(&kind)?;
        let metric = ExerciseMetric::from_name(&metric)?;
        let stage_kind = ["warmup", "drill", "phrase", "carryover"]
            .into_iter()
            .find(|name| *name == stage_kind)
            .ok_or_else(|| WireError("unsupported exercise stage kind".into()))?;
        if duration_s <= 0.0 {
            return fail("duration_s must be positive");
        }
        if tolerance <= 0.0 {
            return fail("tolerance must be positive");
        }
        // sorted() is stable and compares with `<`, as sort_by with partial_cmp does.
        targets.sort_by(|a, b| {
            a.time_s
                .partial_cmp(&b.time_s)
                .unwrap_or(std::cmp::Ordering::Equal)
        });
        check_targets(&targets, scoring_enabled, duration_s)?;
        let tolerance_unit = match tolerance_unit {
            None => Some("hz"),
            value => one_of(value, &["cents", "hz"]),
        };
        let tolerance_unit = ErrorUnit::from_name(tolerance_unit.unwrap_or(""))?;
        if has_duplicate(sequences.iter().map(|sequence| &sequence.id)) {
            return fail("sequences must have unique ids");
        }
        if syllable_points
            .iter()
            .any(|point| point.time_s > duration_s)
        {
            return fail("syllable_points times must not exceed duration_s");
        }
        let members = |group: &String| {
            sequences
                .iter()
                .filter(|s| s.group.as_ref() == Some(group))
                .count()
        };
        for sequence in &sequences {
            if let Some(supplied) = &sequence.supplied_group {
                let own = usize::from(sequence.group.as_ref() == Some(supplied));
                if members(supplied) <= own {
                    return fail("supplied_group must name another sequence's group");
                }
            }
            for segment in &sequence.segments {
                if segment.advance == "steady" && !scoring_enabled {
                    return fail("steady advance requires a scored target");
                }
                if !segment.syllables.is_empty() && segment.syllables.len() != syllable_points.len()
                {
                    return fail("syllables require one syllable per syllable_points entry");
                }
            }
        }
        Ok(Self {
            definition: ExerciseDefinition {
                id,
                kind,
                metric,
                duration_s,
                tolerance,
                targets,
                scoring_enabled,
                tolerance_unit,
            },
            title,
            summary,
            cue,
            guardrail,
            stage_kind,
            sequences,
            syllable_points,
        })
    }

    /// `ExerciseDefinition.to_dict()`.
    pub fn to_wire(&self) -> Json {
        let definition = &self.definition;
        let text = |value: &str| Json::Str(value.to_owned());
        let optional = |value: &Option<String>| value.as_deref().map_or(Json::Null, text);
        let points = |points: &[ExerciseTargetPoint]| {
            Json::Array(
                points
                    .iter()
                    .map(|point| {
                        object([
                            ("time_s", Json::Float(point.time_s)),
                            ("value", Json::Float(point.value)),
                        ])
                    })
                    .collect(),
            )
        };
        let segment = |segment: &Segment| {
            object([
                ("id", text(&segment.id)),
                ("text", optional(&segment.text)),
                ("title", optional(&segment.title)),
                ("instruction", optional(&segment.instruction)),
                (
                    "syllables",
                    Json::Array(segment.syllables.iter().map(|s| text(s)).collect()),
                ),
                ("feedback", text(segment.feedback)),
                (
                    "shows_supplied_text",
                    Json::Bool(segment.shows_supplied_text),
                ),
                ("advance", text(segment.advance)),
            ])
        };
        let sequence = |sequence: &SegmentSequence| {
            object([
                ("id", text(&sequence.id)),
                ("title", text(&sequence.title)),
                (
                    "segments",
                    Json::Array(sequence.segments.iter().map(segment).collect()),
                ),
                ("end", text(sequence.end)),
                ("start", text(sequence.start)),
                ("description", text(&sequence.description)),
                ("group", optional(&sequence.group)),
                ("supplied_group", optional(&sequence.supplied_group)),
            ])
        };
        object([
            ("schema_version", text("exercise-definition-v2")),
            ("id", text(&definition.id)),
            ("title", text(&self.title)),
            ("kind", text(definition.kind.as_str())),
            ("metric", text(definition.metric.as_str())),
            ("duration_s", Json::Float(definition.duration_s)),
            ("tolerance", Json::Float(definition.tolerance)),
            ("targets", points(&definition.targets)),
            ("summary", text(&self.summary)),
            ("cue", text(&self.cue)),
            ("guardrail", self.guardrail.map_or(Json::Null, text)),
            ("stage_kind", text(self.stage_kind)),
            ("scoring_enabled", Json::Bool(definition.scoring_enabled)),
            ("tolerance_unit", text(definition.tolerance_unit.as_str())),
            (
                "sequences",
                Json::Array(self.sequences.iter().map(sequence).collect()),
            ),
            ("syllable_points", points(&self.syllable_points)),
            (
                "separation_policy",
                definition.separation_policy().map_or(Json::Null, text),
            ),
        ])
    }
}
