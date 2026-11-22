//! Per-packet scoring of a live take against an exercise target.
//!
//! Port of `src/vocal_analyzer/exercises/scoring.py` and of the parts of
//! `src/vocal_analyzer/exercises/models.py` that scoring reads: the `ExerciseDefinition`
//! fields, its `separation_policy`, `UNSCORED_REASONS` and `ExerciseFrameScore`. A
//! definition is taken as the reference has already validated it, with its targets
//! sorted by time. `math.log2` and Python's `**` are the platform's and `libm::log2` and
//! `libm::pow` are the port's, so a score in cents agrees to the rounding of `log2`.

use crate::InvalidArgument;

/// `EXERCISE_SCORE_SCHEMA_VERSION`.
pub const EXERCISE_SCORE_SCHEMA_VERSION: &str = "exercise-score-v3";

/// `UNSCORED_REASONS`: the separation policies that leave a frame without a verdict, and
/// the reason the score carries.
pub const UNSCORED_REASONS: [(&str, &str); 2] = [
    ("unscored-narrow-span", "steps too close to score"),
    ("band-only", "scored on the target band"),
];

/// `ExerciseKind`.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ExerciseKind {
    ConstantPitch,
    PitchGlide,
    PitchStair,
    Chant,
    Intonation,
    ResonanceTarget,
    SovteWarmup,
    PhraseRead,
    CarryoverPrompt,
}

impl ExerciseKind {
    /// `VALID_EXERCISE_KINDS`, in the reference's order.
    pub const ALL: [Self; 9] = [
        Self::ConstantPitch,
        Self::PitchGlide,
        Self::PitchStair,
        Self::Chant,
        Self::Intonation,
        Self::ResonanceTarget,
        Self::SovteWarmup,
        Self::PhraseRead,
        Self::CarryoverPrompt,
    ];

    pub fn as_str(self) -> &'static str {
        match self {
            Self::ConstantPitch => "constant_pitch",
            Self::PitchGlide => "pitch_glide",
            Self::PitchStair => "pitch_stair",
            Self::Chant => "chant",
            Self::Intonation => "intonation",
            Self::ResonanceTarget => "resonance_target",
            Self::SovteWarmup => "sovte_warmup",
            Self::PhraseRead => "phrase_read",
            Self::CarryoverPrompt => "carryover_prompt",
        }
    }

    pub fn from_name(name: &str) -> Result<Self, InvalidArgument> {
        Self::ALL
            .into_iter()
            .find(|kind| kind.as_str() == name)
            .ok_or(InvalidArgument("unsupported exercise kind"))
    }

    /// `MOVING_PITCH_KINDS`.
    fn is_moving_pitch(self) -> bool {
        matches!(self, Self::PitchStair | Self::PitchGlide | Self::Intonation)
    }
}

/// `ExerciseMetric`.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ExerciseMetric {
    PitchHz,
    FormantDispersionHz,
}

impl ExerciseMetric {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::PitchHz => "pitch_hz",
            Self::FormantDispersionHz => "formant_dispersion_hz",
        }
    }

    pub fn from_name(name: &str) -> Result<Self, InvalidArgument> {
        [Self::PitchHz, Self::FormantDispersionHz]
            .into_iter()
            .find(|metric| metric.as_str() == name)
            .ok_or(InvalidArgument("unsupported exercise metric"))
    }
}

/// `ErrorUnit`.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ErrorUnit {
    Cents,
    Hz,
}

impl ErrorUnit {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Cents => "cents",
            Self::Hz => "hz",
        }
    }

    pub fn from_name(name: &str) -> Result<Self, InvalidArgument> {
        [Self::Cents, Self::Hz]
            .into_iter()
            .find(|unit| unit.as_str() == name)
            .ok_or(InvalidArgument("unsupported tolerance_unit"))
    }
}

/// `ExerciseTargetPoint`.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct ExerciseTargetPoint {
    pub time_s: f64,
    pub value: f64,
}

/// `ExerciseDefinition.__post_init__`'s checks on `targets`, sorted by `time_s`: an
/// unscored exercise may prescribe no value, a scored one needs a target, and the targets
/// run from 0.0 s to at most `duration_s`.
pub fn check_targets(
    targets: &[ExerciseTargetPoint],
    scoring_enabled: bool,
    duration_s: f64,
) -> Result<(), InvalidArgument> {
    if targets.is_empty() && scoring_enabled {
        return Err(InvalidArgument("a scored exercise needs targets"));
    }
    if targets.first().is_some_and(|first| first.time_s != 0.0) {
        return Err(InvalidArgument("first target must start at 0.0s"));
    }
    if targets.last().is_some_and(|last| last.time_s > duration_s) {
        return Err(InvalidArgument("target times must not exceed duration_s"));
    }
    Ok(())
}

/// The `ExerciseDefinition` fields scoring reads.
#[derive(Debug, Clone, PartialEq)]
pub struct ExerciseDefinition {
    pub id: String,
    pub kind: ExerciseKind,
    pub metric: ExerciseMetric,
    pub duration_s: f64,
    pub tolerance: f64,
    /// Sorted by `time_s`, the first at 0.0, as the reference's `__post_init__` leaves
    /// them. Empty only when `scoring_enabled` is false.
    pub targets: Vec<ExerciseTargetPoint>,
    pub scoring_enabled: bool,
    pub tolerance_unit: ErrorUnit,
}

impl ExerciseDefinition {
    /// `separation_policy`: `None`, `"scored"`, `"unscored-narrow-span"` or
    /// `"band-only"`.
    pub fn separation_policy(&self) -> Option<&'static str> {
        if self.kind == ExerciseKind::PhraseRead {
            return Some("band-only");
        }
        if !self.kind.is_moving_pitch() || self.targets.is_empty() {
            return None;
        }
        let low = self
            .targets
            .iter()
            .map(|point| point.value)
            .fold(f64::INFINITY, f64::min);
        let high = self
            .targets
            .iter()
            .map(|point| point.value)
            .fold(f64::NEG_INFINITY, f64::max);
        let (top, bottom) = match self.tolerance_unit {
            ErrorUnit::Cents => (
                high * libm::pow(2.0, -self.tolerance / 1200.0),
                low * libm::pow(2.0, self.tolerance / 1200.0),
            ),
            ErrorUnit::Hz => (high - self.tolerance, low + self.tolerance),
        };
        Some(if top <= bottom {
            "unscored-narrow-span"
        } else {
            "scored"
        })
    }
}

/// `ExerciseFrameScore`: per-packet exercise target adherence.
#[derive(Debug, Clone, PartialEq)]
pub struct ExerciseFrameScore {
    pub schema_version: &'static str,
    pub exercise_id: String,
    pub timestamp_s: f64,
    pub metric: &'static str,
    pub target_value: Option<f64>,
    pub observed_value: Option<f64>,
    pub error: Option<f64>,
    pub error_unit: &'static str,
    pub reason: Option<&'static str>,
    pub within_target: bool,
    pub score: f64,
    pub reasons: Vec<&'static str>,
}

/// Python's `x % y` on floats: the result takes the sign of `y`.
fn python_mod(x: f64, y: f64) -> f64 {
    let remainder = x % y;
    if remainder == 0.0 {
        0.0_f64.copysign(y)
    } else if (remainder < 0.0) != (y < 0.0) {
        remainder + y
    } else {
        remainder
    }
}

/// `target_value_at`: the target interpolated at `timestamp_s`, looping after the
/// exercise duration; `None` for an exercise that prescribes no value.
pub fn target_value_at(exercise: &ExerciseDefinition, timestamp_s: f64) -> Option<f64> {
    let (&first, rest) = exercise.targets.split_first()?;
    let t = python_mod(timestamp_s, exercise.duration_s);
    let mut previous = first;
    for &current in rest {
        if t <= current.time_s {
            let span = current.time_s - previous.time_s;
            if span <= 0.0 {
                return Some(current.value);
            }
            let fraction = (t - previous.time_s) / span;
            return Some(previous.value + ((current.value - previous.value) * fraction));
        }
        previous = current;
    }
    Some(previous.value)
}

/// What one live packet offers the scorer (`score_exercise_frame`'s keyword arguments).
#[derive(Debug, Clone, Copy, PartialEq, Default)]
pub struct ExerciseFrame {
    pub timestamp_s: f64,
    pub voiced: bool,
    pub pitch_ambiguous: bool,
    pub f0_hz: Option<f64>,
    pub formant_dispersion_hz: Option<f64>,
}

/// `score_exercise_frame`: score one realtime packet against the exercise target.
pub fn score_exercise_frame(
    exercise: &ExerciseDefinition,
    frame: &ExerciseFrame,
) -> ExerciseFrameScore {
    let timestamp_s = frame.timestamp_s;
    let target = target_value_at(exercise, timestamp_s);
    let pitch = exercise.metric == ExerciseMetric::PitchHz;
    let observed = if pitch {
        frame.f0_hz
    } else {
        frame.formant_dispersion_hz
    };
    let mut reasons = vec!["live_preview"];
    if exercise.metric == ExerciseMetric::FormantDispersionHz {
        reasons.push("experimental_resonance");
    }
    // A scored exercise always has targets (`ExerciseConfig`), so `target` is `None`
    // only on an unscored one.
    let unscored_reason = if !exercise.scoring_enabled || target.is_none() {
        Some("uncalibrated_estimator")
    } else if pitch && !frame.voiced {
        // Voicing is checked first: a silent frame is "unvoiced" even while a pitch
        // conflict is unresolved.
        Some("unvoiced")
    } else if pitch && frame.pitch_ambiguous {
        Some("pitch_ambiguous")
    } else if observed.is_none_or(|value| {
        exercise.tolerance_unit == ErrorUnit::Cents && !(value.is_finite() && value > 0.0)
    }) {
        Some("missing_metric")
    } else {
        None
    };
    let score = |observed_value, error, within_target, score, reasons, reason| ExerciseFrameScore {
        schema_version: EXERCISE_SCORE_SCHEMA_VERSION,
        exercise_id: exercise.id.clone(),
        timestamp_s,
        metric: exercise.metric.as_str(),
        target_value: target,
        observed_value,
        error,
        error_unit: exercise.tolerance_unit.as_str(),
        reason,
        within_target,
        score,
        reasons,
    };
    if let Some(code) = unscored_reason {
        reasons.push(code);
        return score(None, None, false, 0.0, reasons, None);
    }
    let observed = observed.expect("a missing metric is unscored above");
    let target = target.expect("an exercise without targets is unscored above");
    let policy = exercise.separation_policy();
    if let Some(&(_, reason)) = UNSCORED_REASONS
        .iter()
        .find(|(name, _)| Some(*name) == policy)
    {
        // The observed value stays so the live trace still draws; no verdict.
        return score(Some(observed), None, false, 0.0, reasons, Some(reason));
    }

    let error = match exercise.tolerance_unit {
        ErrorUnit::Cents => 1200.0 * libm::log2(observed / target),
        ErrorUnit::Hz => observed - target,
    };
    let abs_error = error.abs();
    let within = abs_error <= exercise.tolerance;
    reasons.push(if within {
        "target_met"
    } else if error < 0.0 {
        "below_target"
    } else {
        "above_target"
    });
    // Python's `max(0.0, x)` keeps 0.0 unless x is greater.
    let unclamped = 1.0 - (abs_error / (exercise.tolerance * 2.0));
    let value = if unclamped > 0.0 { unclamped } else { 0.0 };
    score(Some(observed), Some(error), within, value, reasons, None)
}
