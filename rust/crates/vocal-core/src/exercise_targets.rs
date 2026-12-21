//! Practice pitch targets from the history selected by each host.

use crate::exercise_parsing::{Result, array, numeric, optional_number};
use crate::json::{Json, object, parse};
use crate::numeric::median;
use crate::rounding::python_round;

const MIN_HZ: f64 = 60.0;
const MAX_HZ: f64 = 700.0;
const MIN_SPAN_HZ: f64 = 24.0;

#[derive(Debug, Clone, Copy)]
pub struct PitchSummary {
    pub median: f64,
    pub min: f64,
    pub max: f64,
}

#[derive(Debug, Clone, Copy)]
pub struct ExerciseTargetProfile {
    pub pitch_anchor_hz: f64,
    pub pitch_low_hz: f64,
    pub pitch_high_hz: f64,
    pub history_count: usize,
    pub pitch_anchor_source: &'static str,
    low_from_anchor: bool,
    high_from_anchor: bool,
}

fn positive_median(pitches: &[PitchSummary], field: fn(&PitchSummary) -> f64) -> Option<f64> {
    let values: Vec<_> = pitches.iter().map(field).filter(|v| *v > 0.0).collect();
    (!values.is_empty()).then(|| median(&values))
}

pub fn derive_exercise_target_profile(
    pitches: &[PitchSummary],
    saved_pitch_anchor_hz: Option<f64>,
) -> ExerciseTargetProfile {
    let history = positive_median(pitches, |p| p.median);
    let (raw, source) = match (saved_pitch_anchor_hz, history) {
        (Some(saved), _) => (saved, "saved"),
        (None, Some(value)) => (value, "history"),
        (None, None) => (180.0, "default"),
    };
    // Python's min(upper, value) selects the upper bound for a saved NaN.
    let anchor = if raw.is_nan() {
        MAX_HZ
    } else {
        raw.clamp(MIN_HZ, MAX_HZ)
    };
    let scale = match (saved_pitch_anchor_hz, history) {
        (Some(_), Some(value)) => anchor / value.clamp(MIN_HZ, MAX_HZ),
        _ => 1.0,
    };
    let a = positive_median(pitches, |p| p.min).map_or(anchor - 20.0, |v| v * scale);
    let b = positive_median(pitches, |p| p.max).map_or(anchor + 20.0, |v| v * scale);
    let mut low = a.min(b).clamp(MIN_HZ, anchor);
    let mut high = a.max(b).clamp(anchor, MAX_HZ);
    let widen = high - low < MIN_SPAN_HZ;
    if widen {
        low = anchor - MIN_SPAN_HZ / 2.0;
        high = anchor + MIN_SPAN_HZ / 2.0;
        if low < MIN_HZ {
            high += MIN_HZ - low;
            low = MIN_HZ;
        }
        if high > MAX_HZ {
            low -= high - MAX_HZ;
            high = MAX_HZ;
        }
    }
    ExerciseTargetProfile {
        pitch_anchor_hz: python_round(anchor, 2),
        pitch_low_hz: python_round(low, 2),
        pitch_high_hz: python_round(high, 2),
        history_count: pitches.len(),
        pitch_anchor_source: source,
        low_from_anchor: !widen && a.min(b) > anchor,
        high_from_anchor: !widen && a.max(b) < anchor,
    }
}

/// Derive the pitch targets from a saved anchor and recent pitch summaries.
///
/// # Errors
/// Rejects invalid JSON, malformed pitch inputs or non-finite output.
pub fn exercise_target_profile_json(request: &str) -> Result<String> {
    let data = parse(request)?;
    let profile = targets_from_request(&data)?;
    profile.to_wire(&data).dump(false)
}

pub(crate) fn targets_from_request(data: &Json) -> Result<ExerciseTargetProfile> {
    let pitches = array(data, "pitches")?
        .iter()
        .map(|p| {
            Ok(PitchSummary {
                median: numeric("median", p.get("median"))?,
                min: numeric("min", p.get("min"))?,
                max: numeric("max", p.get("max"))?,
            })
        })
        .collect::<Result<Vec<_>>>()?;
    let saved = optional_number(data, "saved_pitch_anchor_hz")?;
    Ok(derive_exercise_target_profile(&pitches, saved))
}

impl ExerciseTargetProfile {
    pub(crate) fn to_wire(self, data: &Json) -> Json {
        // Python preserves an integer override wherever min/max selected it directly.
        let hz = |value, from_anchor| match data.get("saved_pitch_anchor_hz") {
            Some(Json::Int(n)) if from_anchor && MIN_HZ < *n as f64 && (*n as f64) < MAX_HZ => {
                Json::Int(*n)
            }
            _ => Json::Float(value),
        };
        object([
            ("pitch_anchor_hz", hz(self.pitch_anchor_hz, true)),
            ("pitch_low_hz", hz(self.pitch_low_hz, self.low_from_anchor)),
            (
                "pitch_high_hz",
                hz(self.pitch_high_hz, self.high_from_anchor),
            ),
            ("history_count", Json::Int(self.history_count as i64)),
            (
                "pitch_anchor_source",
                Json::Str(self.pitch_anchor_source.to_owned()),
            ),
        ])
    }
}
