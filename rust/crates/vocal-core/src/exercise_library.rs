//! Practice exercises for the selected goal, recent pitch summaries and saved anchor.

use crate::exercise_config::ExerciseConfig;
use crate::exercise_parsing::{Result, fail};
use crate::exercise_plan::{Direction, direction, session_plan};
use crate::exercise_scoring::{
    ErrorUnit, ExerciseDefinition, ExerciseKind, ExerciseMetric, ExerciseTargetPoint,
};
use crate::exercise_targets::{ExerciseTargetProfile, targets_from_request};
use crate::exercise_texts::{darker_brighter, stair_phrases, standard_passage, vowel_chains};
use crate::goal_profiles::profile_from_request;
use crate::json::{Json, object, parse};

// The 90th percentile of live packet deviations from the take median was 103.8 Hz
// on synthetic harmonic vowels and 117.2 Hz on klattwerk vowels, rounded up to 10 Hz.
const LIVE_RESONANCE_TOLERANCE_HZ: f64 = 120.0;

fn point(time_s: f64, value: f64) -> ExerciseTargetPoint {
    ExerciseTargetPoint { time_s, value }
}

fn exercise(
    kind: ExerciseKind,
    title: &str,
    duration_s: f64,
    tolerance: f64,
    targets: Vec<ExerciseTargetPoint>,
    summary: &str,
    cue: &str,
) -> ExerciseConfig {
    let resonance = kind == ExerciseKind::ResonanceTarget;
    ExerciseConfig {
        definition: ExerciseDefinition {
            id: match kind {
                ExerciseKind::Intonation => "intonation-arc".into(),
                _ => kind.as_str().replace('_', "-"),
            },
            kind,
            metric: if resonance {
                ExerciseMetric::FormantDispersionHz
            } else {
                ExerciseMetric::PitchHz
            },
            duration_s,
            tolerance,
            targets,
            scoring_enabled: !resonance,
            tolerance_unit: if resonance {
                ErrorUnit::Hz
            } else {
                ErrorUnit::Cents
            },
        },
        title: title.into(),
        summary: summary.into(),
        cue: cue.into(),
        guardrail: None,
        stage_kind: match kind {
            ExerciseKind::SovteWarmup => "warmup",
            ExerciseKind::PhraseRead => "phrase",
            ExerciseKind::CarryoverPrompt => "carryover",
            _ => "drill",
        },
        sequences: match kind {
            ExerciseKind::PitchStair => vec![stair_phrases()],
            ExerciseKind::PhraseRead => vec![standard_passage()],
            _ => vec![],
        },
        syllable_points: vec![],
    }
}

fn resonance_contrast() -> ExerciseConfig {
    let mut contrast = exercise(
        ExerciseKind::ResonanceTarget,
        "Same pitch, darker then brighter",
        10.0,
        LIVE_RESONANCE_TOLERANCE_HZ,
        vec![],
        "Say 'ah' twice on the same note. Change only how bright it sounds.",
        "Listen for a change in brightness while the note stays steady.",
    );
    contrast.definition.id = "resonance-contrast".into();
    contrast.guardrail = Some("pitch_band");
    contrast.sequences = vec![darker_brighter()];
    contrast
}

fn exercises(
    profile: ExerciseTargetProfile,
    pitch: Direction,
    resonance: Direction,
) -> [ExerciseConfig; 10] {
    use ExerciseKind::*;
    let anchor = profile.pitch_anchor_hz;
    let low = profile.pitch_low_hz;
    let high = profile.pitch_high_hz;
    let steady = |duration| vec![point(0.0, anchor), point(duration, anchor)];
    let arc = || {
        vec![
            point(0.0, anchor),
            point(3.0, anchor + (high - anchor) * 0.6),
            point(6.0, anchor),
            point(9.0, high),
        ]
    };
    // Training falling endings and less pitch movement made voices sound more masculine to
    // listeners (Papeleu et al. 2026), so a goal of lower pitch halves the rise and then falls
    // for the rest of the arc. A long fall leaves less of it near one held note than a late one.
    let (intonation, intonation_summary, intonation_cue) = if pitch == Direction::Lower {
        (
            vec![
                point(0.0, anchor),
                point(3.0, anchor + (high - anchor) * 0.3),
                point(9.0, low),
            ],
            "Follow a small rise and a longer fall, as in a statement.",
            "Let your voice fall, as when you agree and say 'right'. If it takes effort, make the fall smaller.",
        )
    } else {
        (
            arc(),
            "Follow a small rise and fall, as in a question.",
            "Rise toward the end, as when you ask 'right?'.",
        )
    };
    let glide = if pitch == Direction::Lower {
        (high, low)
    } else {
        (low, high)
    };
    let mut stair = Vec::new();
    let mut syllables = Vec::new();
    // Each two-second step holds for 1.7 seconds with the syllable halfway through.
    for (index, value) in [low, anchor, high, anchor, low].into_iter().enumerate() {
        let start = index as f64 * 2.0;
        stair.extend([point(start, value), point(start + 1.7, value)]);
        syllables.push(point(start + 0.85, value));
    }
    stair.push(point(10.0, low));
    [
        exercise(
            SovteWarmup,
            "Warmup, straw hum",
            8.0,
            290.0,
            steady(8.0),
            "An easy hum to start.",
            "Hum through a straw, or on 'mmm', and feel the buzz on your lips. Keep it easy.",
        ),
        exercise(
            ConstantPitch,
            "Constant pitch",
            8.0,
            115.0,
            steady(8.0),
            "Hold a steady pitch near your recent median.",
            "Hold one easy note on 'ah', at an effort you could keep up.",
        ),
        exercise(
            PitchGlide,
            "Pitch glide",
            8.0,
            175.0,
            vec![point(0.0, glide.0), point(8.0, glide.1)],
            "Glide across your recent comfortable pitch range.",
            match pitch {
                Direction::Raise => {
                    "Glide up lightly, as if calling to a friend across a small room. If it takes effort, make the glide smaller."
                }
                Direction::Lower => {
                    "Glide down and let the note settle, like a relaxed 'hmm'. If it takes effort, make the glide smaller."
                }
                Direction::Neutral => {
                    "Glide evenly across your easy range. If it takes effort, make the glide smaller."
                }
            },
        ),
        ExerciseConfig {
            syllable_points: syllables,
            ..exercise(
                PitchStair,
                "Pitch stair",
                10.0,
                155.0,
                stair,
                "Step between low, middle and high targets.",
                "Step up and down as on stairs. Settle on each note before the next.",
            )
        },
        exercise(
            Chant,
            "Chant",
            10.0,
            95.0,
            steady(10.0),
            "Chant on one note, close to your recent pitch.",
            "Chant 'na-na-na' softly and evenly.",
        ),
        exercise(
            Intonation,
            "Intonation arc",
            9.0,
            155.0,
            intonation,
            intonation_summary,
            intonation_cue,
        ),
        ExerciseConfig {
            sequences: vowel_chains(),
            ..exercise(
                ResonanceTarget,
                "Resonance target",
                10.0,
                LIVE_RESONANCE_TOLERANCE_HZ,
                vec![],
                "Watch your live resonance move. It is not scored.",
                match resonance {
                    Direction::Raise => {
                        "Keep the sound bright and forward, as if the tone lands behind your top teeth."
                    }
                    Direction::Lower => {
                        "Let the sound open and settle back, as if it fills the space behind your tongue."
                    }
                    Direction::Neutral => {
                        "Try a brighter vowel, then a darker one, and listen to the difference."
                    }
                },
            )
        },
        resonance_contrast(),
        exercise(
            PhraseRead,
            "Phrase, read a line",
            9.0,
            175.0,
            arc(),
            "Read the standard passage aloud at your own pace.",
            match resonance {
                Direction::Raise => {
                    "Read it as you would tell a friend good news, keeping the sound bright."
                }
                Direction::Lower => {
                    "Read it as you would tell a friend good news, keeping the sound warm."
                }
                Direction::Neutral => "Read it as you would tell a friend good news.",
            },
        ),
        exercise(
            CarryoverPrompt,
            "Carryover, say it like you'd say it",
            8.0,
            230.0,
            steady(8.0),
            "Speak freely with the gauges hidden.",
            "Answer out loud as you would in conversation: what did you have for breakfast?",
        ),
    ]
}

/// Build the Practice library and guided plan for the requested goal and pitch history.
///
/// # Errors
/// Rejects invalid JSON, an unknown goal, invalid overrides or pitch inputs, a missing guided exercise or a
/// non-finite value in the generated library.
pub fn exercise_library_json(request: &str) -> Result<String> {
    let data = parse(request)?;
    let Some(Json::Str(key)) = data.get("key") else {
        return fail("Profile key must be a string");
    };
    let goal = profile_from_request(&data, key)?;
    let profile = targets_from_request(&data)?;
    let anchor = (profile.history_count > 0).then_some(profile.pitch_anchor_hz);
    let pitch = direction(&goal, "pitch", anchor);
    // Only fixed directions inform resonance cues. Saved dispersion cannot guide a live snapshot.
    let items = exercises(profile, pitch, direction(&goal, "resonance", None));
    object([
        ("schema_version", Json::Str("exercise-library-v1".into())),
        ("profile", profile.to_wire(&data)),
        (
            "items",
            Json::Array(items.iter().map(ExerciseConfig::to_wire).collect()),
        ),
        ("session_plan", session_plan(&items, pitch, profile)?),
    ])
    .dump(false)
}
