//! Practice bands are independent of the classification ranges used in saved reports.

use crate::exercise_parsing::{Result, boolean, fail, numeric, optional_number, repr_str};
use crate::json::{Json, object, parse};

#[derive(Clone, Copy, Debug)]
pub struct Band {
    pub low: f64,
    pub high: f64,
}

#[derive(Clone, Copy, Debug, Default)]
pub struct BandOverride {
    pub low: Option<f64>,
    pub high: Option<f64>,
}

impl Band {
    fn resolve(self, bounds: BandOverride) -> Option<Self> {
        let low = bounds.low.unwrap_or(self.low);
        let high = bounds.high.unwrap_or(self.high);
        (low < high).then_some(Self { low, high })
    }
}

pub fn target_state(band: Option<Band>, value: Option<f64>) -> Option<&'static str> {
    let (band, value) = (band?, value?);
    Some(if band.low <= value && value <= band.high {
        "in"
    } else if value < band.low {
        "below"
    } else {
        // The reference's final branch includes unordered comparisons (NaN).
        "above"
    })
}

#[derive(Clone, Copy, Debug)]
pub struct Target {
    pub metric: &'static str,
    pub label: &'static str,
    pub direction: &'static str,
    pub band_label: &'static str,
    pub band: Band,
    overridden: bool,
}

#[derive(Clone, Copy, Debug)]
pub struct GoalProfile {
    pub key: &'static str,
    pub display_name: &'static str,
    pub description: &'static str,
    pub targets: Option<[Target; 3]>,
    pub classify_metrics: &'static [&'static str],
}

const fn reference(
    key: &'static str,
    display_name: &'static str,
    label: &'static str,
    direction: &'static str,
    band_label: &'static str,
    pitch: Band,
    resonance: Band,
) -> GoalProfile {
    GoalProfile {
        key,
        display_name,
        description: "Bands for pitch, resonance and expressiveness.",
        targets: Some([
            Target {
                overridden: false,
                metric: "pitch",
                label,
                direction,
                band_label,
                band: pitch,
            },
            Target {
                overridden: false,
                metric: "resonance",
                label,
                direction,
                band_label,
                band: resonance,
            },
            Target {
                overridden: false,
                metric: "expressiveness",
                label,
                direction: "center",
                band_label: "Continuity target",
                band: Band {
                    low: 3.0,
                    high: 6.0,
                },
            },
        ]),
        classify_metrics: &["pitch", "resonance"],
    }
}

pub const BUILTIN_PROFILES: [GoalProfile; 4] = [
    reference(
        "feminine_reference",
        "Feminine reference",
        "feminine",
        "up",
        "Feminine target",
        Band {
            low: 165.0,
            high: 255.0,
        },
        Band {
            low: 1175.0,
            high: 1300.0,
        },
    ),
    reference(
        "masculine_reference",
        "Masculine reference",
        "masculine",
        "down",
        "Masculine target",
        Band {
            low: 90.0,
            high: 155.0,
        },
        Band {
            low: 990.0,
            high: 1100.0,
        },
    ),
    reference(
        "androgynous_reference",
        "Androgynous reference",
        "androgynous",
        "center",
        "Androgynous target",
        Band {
            low: 145.0,
            high: 175.0,
        },
        Band {
            low: 1100.0,
            high: 1175.0,
        },
    ),
    GoalProfile {
        key: "custom_tracking_only",
        display_name: "Tracking only",
        description: "No bands; your numbers over time.",
        targets: None,
        classify_metrics: &[],
    },
];

/// # Errors
/// Returns the list of valid keys in the error if `key` names no built-in profile.
pub fn get_profile(key: &str) -> Result<GoalProfile> {
    if let Some(profile) = BUILTIN_PROFILES
        .into_iter()
        .find(|profile| profile.key == key)
    {
        return Ok(profile);
    }
    let mut keys = BUILTIN_PROFILES.map(|profile| profile.key);
    keys.sort_unstable();
    let mut quoted = String::new();
    repr_str(key, &mut quoted);
    fail(format!(
        "Unknown voice goal profile {quoted}. Valid profiles: {}.",
        keys.join(", ")
    ))
}

/// # Errors
/// Rejects any key outside the built-in profile catalog.
pub fn validate_profile_key(key: &str) -> Result<&'static str> {
    Ok(get_profile(key)?.key)
}

pub fn resolve_effective_profile(
    mut base: GoalProfile,
    overrides: &[(&str, BandOverride)],
    show_classification: bool,
) -> GoalProfile {
    for target in base.targets.iter_mut().flatten() {
        if let Some((_, bounds)) = overrides
            .iter()
            .find(|(metric, _)| *metric == target.metric)
            && let Some(band) = target.band.resolve(*bounds)
        {
            target.band = band;
            target.overridden = true;
        }
    }
    if !show_classification {
        base.classify_metrics = &[];
    }
    base
}

pub(crate) fn text(s: &str) -> Json {
    Json::Str(s.to_owned())
}

impl GoalProfile {
    fn to_wire(self, overrides: Option<&Json>) -> Json {
        let by_metric = |field: &dyn Fn(&Target) -> Json| {
            Json::Object(
                self.targets
                    .iter()
                    .flatten()
                    .map(|target| (target.metric.to_owned(), field(target)))
                    .collect(),
            )
        };
        object([
            ("key", text(self.key)),
            ("display_name", text(self.display_name)),
            ("description", text(self.description)),
            ("target_labels", by_metric(&|t| text(t.label))),
            ("target_directions", by_metric(&|t| text(t.direction))),
            (
                "classify_metrics",
                Json::Array(self.classify_metrics.iter().map(|m| text(m)).collect()),
            ),
            (
                "target_bands",
                by_metric(&|t| {
                    // Stored reports preserve the numeric type of each accepted override.
                    // The reference uses integer Hz and floating-point semitones.
                    let bounds = overrides
                        .filter(|_| t.overridden)
                        .and_then(|o| o.get(t.metric));
                    let edge = |name: &str, value: f64| match bounds.and_then(|b| b.get(name)) {
                        Some(number) if *number != Json::Null => number.clone(),
                        _ if t.metric == "expressiveness" => Json::Float(value),
                        _ => Json::Int(value as i64),
                    };
                    object([
                        ("label", text(t.band_label)),
                        ("low", edge("low", t.band.low)),
                        ("high", edge("high", t.band.high)),
                    ])
                }),
            ),
        ])
    }
}

/// Both bindings use the same JSON input and Python-compatible float encoding.
///
/// # Errors
/// Rejects malformed requests, unknown actions or profiles, and invalid field types.
pub fn goal_profile_json(request: &str) -> Result<String> {
    let data = parse(request)?;
    let Some(Json::Str(action)) = data.get("action") else {
        return fail("Missing profile action");
    };
    let result = match action.as_str() {
        "catalog" => Json::Array(BUILTIN_PROFILES.map(|p| p.to_wire(None)).into()),
        "state" => {
            let band = match data.get("band") {
                None | Some(Json::Null) => None,
                Some(b) => Some(Band {
                    low: numeric("low", b.get("low"))?,
                    high: numeric("high", b.get("high"))?,
                }),
            };
            target_state(band, optional_number(&data, "value")?).map_or(Json::Null, text)
        }
        "validate" | "resolve" => {
            let Some(Json::Str(key)) = data.get("key") else {
                return fail("Profile key must be a string");
            };
            if action == "validate" {
                text(validate_profile_key(key)?)
            } else {
                profile_from_request(&data, key)?.to_wire(data.get("overrides"))
            }
        }
        _ => return fail("Unknown profile action"),
    };
    result.dump(true)
}

pub(crate) fn profile_from_request(data: &Json, key: &str) -> Result<GoalProfile> {
    let base = get_profile(key)?;
    let show = boolean(
        "show_classification",
        data.get("show_classification").or(Some(&Json::Bool(true))),
    )?;
    let mut overrides = Vec::new();
    for target in base.targets.iter().flatten() {
        if let Some(bounds) = data.get("overrides").and_then(|o| o.get(target.metric)) {
            overrides.push((
                target.metric,
                BandOverride {
                    low: optional_number(bounds, "low")?,
                    high: optional_number(bounds, "high")?,
                },
            ));
        }
    }
    Ok(resolve_effective_profile(base, &overrides, show))
}
