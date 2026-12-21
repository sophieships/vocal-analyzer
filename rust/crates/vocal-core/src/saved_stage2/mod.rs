//! Saved analysis after pitch and formant tracking. Keep PCM out of JSON.
mod acoustics;
mod evidence;
mod perception;
mod timeline;

use crate::exercise_parsing::{Result, fail, finite, numeric};
use crate::goal_profiles::text;
use crate::json::{Json, Json::*, object, parse};
use crate::rounding::python_round as round;

const LOW_SNR: f64 = 30.;
const CLIPPING: f64 = 0.001;

impl Json {
    fn flag(&self, key: &str) -> bool {
        self.field(key) == &Bool(true)
    }

    fn value(&self, key: &str) -> f64 {
        self.number(key).unwrap_or(f64::NAN)
    }

    fn entries(&self) -> &[(String, Json)] {
        if let Object(entries) = self {
            entries
        } else {
            &[]
        }
    }
}

fn scalar(x: f64) -> Json {
    if x.is_finite() { Float(x) } else { Null }
}

/// One synchronous operation. The optional slice carries mono samples or a numeric track.
///
/// # Errors
/// Rejects malformed requests, unknown actions, invalid measurement inputs
/// and results that cannot be serialized.
pub fn saved_stage2_json(request: &str, samples: &[f64]) -> Result<String> {
    let d = parse(request)?;
    let action = d.field("action").string();
    let result = match action {
        "pvqd_contract" => perception::contract()?,
        "features" | "perception" if !matches!(d.field("analysis"), Object(_)) => {
            return fail("Missing analysis");
        }
        "features" => perception::features(d.field("analysis")),
        "perception" => perception::score(&d)?,
        "perception_status" => perception::status(&d),
        "harmonicity" | "warnings" | "failures" | "evidence" | "channel" => {
            evidence::build(action, &d)
        }
        "timeline" => timeline::assemble(&d, samples)?,
        _ => acoustics::measure(action, &d, samples)?,
    };
    result.dump(false)
}
