//! The guided session follows the pitch glide, even when resonance has no direction.

use crate::InvalidArgument;
use crate::exercise_config::ExerciseConfig;
use crate::exercise_parsing::Result;
use crate::exercise_scoring::ExerciseKind;
use crate::exercise_targets::ExerciseTargetProfile;
use crate::goal_profiles::{GoalProfile, target_state};
use crate::json::{Json, object};

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Direction {
    Raise,
    Lower,
    Neutral,
}

pub fn direction(goal: &GoalProfile, metric: &str, anchor: Option<f64>) -> Direction {
    let Some(target) = goal.targets.iter().flatten().find(|t| t.metric == metric) else {
        return Direction::Neutral;
    };
    match target.direction {
        "up" => Direction::Raise,
        "down" => Direction::Lower,
        "center" => match target_state(Some(target.band), anchor) {
            Some("below") => Direction::Raise,
            Some("above") => Direction::Lower,
            _ => Direction::Neutral,
        },
        _ => Direction::Neutral,
    }
}

fn story(direction: Direction, anchor_source: &str) -> (&'static str, &'static str, String) {
    let (id, title, aim) = match direction {
        Direction::Raise => ("guided-lift", "Higher pitch", "raising pitch smoothly"),
        Direction::Lower => ("guided-settle", "Lower pitch", "lowering pitch smoothly"),
        Direction::Neutral => ("guided-balanced", "Balanced", "a smooth pitch glide"),
    };
    let hum = match anchor_source {
        "history" => "The pitch for the opening hum comes from your recent recordings.",
        "saved" => "The opening hum uses your saved practice anchor.",
        _ => "The opening hum uses the default anchor.",
    };
    (id, title, format!("Practice {aim}. {hum}"))
}

pub fn session_plan(
    items: &[ExerciseConfig],
    pitch: Direction,
    profile: ExerciseTargetProfile,
) -> Result<Json> {
    let (id, title, rationale) = story(pitch, profile.pitch_anchor_source);
    // Suggested time on each stage is independent of the duration of one repetition.
    let mut stages = Vec::with_capacity(3);
    for (kind, duration) in [
        (ExerciseKind::SovteWarmup, 120.0),
        (ExerciseKind::PitchGlide, 180.0),
        (ExerciseKind::CarryoverPrompt, 120.0),
    ] {
        let item = items
            .iter()
            .find(|item| item.definition.kind == kind)
            .ok_or(InvalidArgument("missing guided exercise"))?;
        stages.push(object([
            ("exercise_id", Json::Str(item.definition.id.clone())),
            ("stage_kind", Json::Str(item.stage_kind.into())),
            ("title", Json::Str(item.title.clone())),
            ("duration_s", Json::Float(duration)),
        ]));
    }
    Ok(object([
        ("schema_version", Json::Str("session-plan-v1".into())),
        ("plan_id", Json::Str(id.into())),
        ("title", Json::Str(title.into())),
        ("rationale", Json::Str(rationale)),
        ("stages", Json::Array(stages)),
    ]))
}
