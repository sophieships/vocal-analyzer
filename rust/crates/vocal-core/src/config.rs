//! The live analyzer's settings from their wire form, and their normalized wire form.
//!
//! Port of `RealtimeConfig.from_dict`, `__post_init__` and `to_dict`
//! (`src/vocal_analyzer/realtime/models.py`) with the `_validate_*`, `_optional_*` and
//! `_coerce_enabled_metrics` helpers they call: defaults, unknown-key rejection, type,
//! range and cross-field checks in the reference's order, with its messages. A float
//! setting is a Python `float` afterward, so `-0.0` reads back as `0.0` and an integer
//! as a float.

use std::cmp::Ordering;

use crate::exercise_config::ExerciseConfig;
use crate::exercise_scoring::ExerciseMetric;
use crate::json::{self, Json, WireError, object};

type Result<T> = std::result::Result<T, WireError>;

fn fail<T>(message: impl Into<String>) -> Result<T> {
    Err(WireError(message.into()))
}

pub const REALTIME_CONFIG_SCHEMA: &str = "realtime-config-v1";
pub const DEFAULT_MIN_LEVEL_DBFS: f64 = -50.0;
/// `VALID_REALTIME_METRICS`, in the reference's order.
pub const VALID_REALTIME_METRICS: [&str; 7] = [
    "levels",
    "pitch",
    "rolling_pitch",
    "sibilants",
    "quality",
    "resonance",
    "resonance_scale",
];
const DEFAULT_ENABLED_METRICS: [&str; 5] =
    ["levels", "pitch", "rolling_pitch", "sibilants", "quality"];
const KEYS: [&str; 10] = [
    "schema_version",
    "sample_rate_hz",
    "channel_count",
    "pitch_floor_hz",
    "pitch_ceiling_hz",
    "min_level_dbfs",
    "enabled_metrics",
    "rolling_window_s",
    "packet_duration_s",
    "exercise",
];
const DTO: &str = "RealtimeConfig";

/// A validated `RealtimeConfig`.
#[derive(Debug, Clone, PartialEq)]
pub struct AnalyzerConfig {
    pub sample_rate_hz: u32,
    pub channel_count: u32,
    pub pitch_floor_hz: f64,
    pub pitch_ceiling_hz: f64,
    pub min_level_dbfs: f64,
    /// In the order given, repeats kept, as the reference keeps them.
    pub enabled_metrics: Vec<&'static str>,
    pub rolling_window_s: f64,
    pub packet_duration_s: f64,
    pub exercise: Option<ExerciseConfig>,
}

/// `_validate_finite`: a Python `float`, with `-0.0` read as `0.0`.
fn validate_finite(name: &str, value: &Json) -> Result<f64> {
    let Some(numeric) = value.as_f64() else {
        return fail(format!("{name} must be numeric"));
    };
    if !numeric.is_finite() {
        return fail(format!("{name} must be finite"));
    }
    Ok(if numeric == 0.0 { 0.0 } else { numeric })
}

/// `_optional_number`: the default for a missing key, else `_require_number`.
fn optional_number(data: &Json, key: &str, default: f64) -> Result<f64> {
    data.get(key).map_or(Ok(default), |value| {
        validate_finite(key, value)
            .map_err(|error| WireError(format!("{DTO} field '{key}': {}", error.0)))
    })
}

/// `_optional_int`, with an integer outside `i64` saturated: every caller's range check
/// rejects it as it rejects the Python `int`.
fn optional_int(data: &Json, key: &str, default: i64) -> Result<i64> {
    match data.get(key) {
        None => Ok(default),
        Some(Json::Int(value)) => Ok(*value),
        Some(Json::BigInt(digits)) => Ok(if digits.starts_with('-') {
            i64::MIN
        } else {
            i64::MAX
        }),
        Some(_) => fail(format!("{DTO} field '{key}' must be an integer")),
    }
}

/// `_coerce_enabled_metrics(_optional_string_sequence(...))`.
fn enabled_metrics(data: &Json) -> Result<Vec<&'static str>> {
    let Some(value) = data.get("enabled_metrics") else {
        return Ok(DEFAULT_ENABLED_METRICS.to_vec());
    };
    let Json::Array(items) = value else {
        return fail(format!("{DTO} field 'enabled_metrics' must be an array"));
    };
    if !items.iter().all(|item| matches!(item, Json::Str(_))) {
        return fail(format!(
            "{DTO} field 'enabled_metrics' must contain strings"
        ));
    }
    items
        .iter()
        .map(|item| {
            VALID_REALTIME_METRICS
                .into_iter()
                .find(|name| matches!(item, Json::Str(text) if text == name))
                .ok_or_else(|| {
                    let names: Vec<String> = VALID_REALTIME_METRICS
                        .iter()
                        .map(|n| format!("'{n}'"))
                        .collect();
                    WireError(format!(
                        "enabled_metrics contains unsupported metrics: {}",
                        names.join(", ")
                    ))
                })
        })
        .collect()
}

/// `_validate_duration`; its message formats the bounds with Python's `str(float)`.
fn validate_duration(name: &str, value: f64, minimum: f64, maximum: f64) -> Result<f64> {
    if !(minimum <= value && value <= maximum) {
        let (low, high) = (json::float_repr(minimum), json::float_repr(maximum));
        return fail(format!("{name} must be between {low} and {high}"));
    }
    Ok(value)
}

/// What `RealtimeConfig.from_dict` raises for a value that is not an object: its
/// `sorted(set(data) - keys)` and `", ".join(...)`, then `"schema_version" in data` and
/// `data["schema_version"]`, on that value. A scalar is not iterable; a string is a set
/// of characters, none of them a key; a list is a set of its items. Where the reference's
/// message depends on its set's iteration order (unknown items that are not all strings,
/// all of one type, or all numbers in a total order), the message is "must be an object".
fn non_object_error(data: &Json) -> String {
    let requires = format!("{DTO} requires 'schema_version'");
    let unsupported = |mut keys: Vec<&str>| {
        keys.sort_unstable();
        keys.dedup();
        format!("{DTO} contains unsupported keys: {}", keys.join(", "))
    };
    let items = match data {
        Json::Str(text) if text.is_empty() => return requires,
        Json::Str(text) => return unsupported(text.matches(|_: char| true).collect()),
        Json::Array(items) => items,
        other => return format!("'{}' object is not iterable", other.type_name()),
    };
    if let Some(item) = items
        .iter()
        .find(|item| matches!(item, Json::Array(_) | Json::Object(_)))
    {
        return format!(
            "{DTO} keys cannot contain values of type '{}'",
            item.type_name()
        );
    }
    let unknown: Vec<&Json> = items
        .iter()
        .filter(|item| !matches!(item, Json::Str(key) if KEYS.contains(&key.as_str())))
        .collect();
    let Some(first) = unknown.first() else {
        let schema = Json::Str("schema_version".into());
        return if items.contains(&schema) {
            "list indices must be integers or slices, not str".into()
        } else {
            requires
        };
    };
    let strings: Vec<&str> = unknown
        .iter()
        .filter_map(|item| match item {
            Json::Str(text) => Some(text.as_str()),
            _ => None,
        })
        .collect();
    if strings.len() == unknown.len() {
        return unsupported(strings);
    }
    let least = if unknown
        .iter()
        .all(|item| item.type_name() == first.type_name())
    {
        Some(*first)
    } else {
        smallest_number(&unknown)
    };
    match least {
        Some(item) => format!(
            "sequence item 0: expected str instance, {} found",
            item.type_name()
        ),
        None => format!("{DTO} must be an object"),
    }
}

/// The first of the least of `items` by Python's `<`, when all are numbers in a total
/// order (no NaN), as `sorted(set(items))[0]` finds it.
fn smallest_number<'a>(items: &[&'a Json]) -> Option<&'a Json> {
    let mut least = *items.first()?;
    for item in items {
        if python_cmp(item, least)? == Ordering::Less {
            least = item;
        }
    }
    Some(least)
}

/// Python's exact comparison of two numbers `json.loads` returns.
fn python_cmp(a: &Json, b: &Json) -> Option<Ordering> {
    match (a, b) {
        (Json::Bool(a), _) => python_cmp(&Json::Int(i64::from(*a)), b),
        (_, Json::Bool(b)) => python_cmp(a, &Json::Int(i64::from(*b))),
        (Json::Int(a), Json::Int(b)) => Some(a.cmp(b)),
        (Json::Float(a), Json::Float(b)) => a.partial_cmp(b),
        (Json::Int(a), Json::Float(b)) => int_float_cmp(*a, *b),
        (Json::Float(_), Json::Int(_) | Json::BigInt(_)) => python_cmp(b, a).map(Ordering::reverse),
        (Json::BigInt(a), Json::BigInt(b)) => Some(decimal_cmp(a, b)),
        (Json::BigInt(a), Json::Int(_)) => Some(decimal_cmp(a, "0")),
        (Json::Int(_), Json::BigInt(b)) => Some(decimal_cmp("0", b)),
        (Json::BigInt(a), Json::Float(b)) if b.is_nan() => None,
        (Json::BigInt(_), Json::Float(b)) if b.is_infinite() => Some(if *b > 0.0 {
            Ordering::Less
        } else {
            Ordering::Greater
        }),
        // Rounding is monotonic, so a rounded value unequal to `b` orders `a` exactly.
        (Json::BigInt(a), Json::Float(b)) => match a.parse::<f64>().ok()?.partial_cmp(b)? {
            Ordering::Equal => Some(decimal_cmp(a, &format!("{b:.0}"))),
            order => Some(order),
        },
        _ => None,
    }
}

fn int_float_cmp(a: i64, b: f64) -> Option<Ordering> {
    const LIMIT: f64 = 9_223_372_036_854_775_808.0;
    if b.is_nan() {
        return None;
    }
    if b >= LIMIT {
        return Some(Ordering::Less);
    }
    if b < -LIMIT {
        return Some(Ordering::Greater);
    }
    let whole = b.trunc();
    Some(a.cmp(&(whole as i64)).then(whole.partial_cmp(&b)?))
}

/// The order of two decimal integers written without leading zeros.
fn decimal_cmp(a: &str, b: &str) -> Ordering {
    match (a.strip_prefix('-'), b.strip_prefix('-')) {
        (Some(a), Some(b)) => decimal_cmp(b, a),
        (Some(_), None) => Ordering::Less,
        (None, Some(_)) => Ordering::Greater,
        (None, None) => a.len().cmp(&b.len()).then(a.cmp(b)),
    }
}

impl AnalyzerConfig {
    /// `RealtimeConfig.from_dict(json.loads(text))`.
    ///
    /// # Errors
    /// Rejects malformed JSON or a configuration rejected by [`Self::from_wire`].
    pub fn from_json(text: &str) -> Result<Self> {
        Self::from_wire(&json::parse(text)?)
    }

    /// `RealtimeConfig.from_dict(data)`.
    ///
    /// # Errors
    /// Rejects unsupported schemas, invalid settings and incompatible exercise or metric choices.
    pub fn from_wire(data: &Json) -> Result<Self> {
        let Json::Object(entries) = data else {
            return fail(non_object_error(data));
        };
        let mut unknown: Vec<&str> = entries
            .iter()
            .map(|(key, _)| key.as_str())
            .filter(|key| !KEYS.contains(key))
            .collect();
        unknown.sort_unstable();
        if !unknown.is_empty() {
            return fail(format!(
                "{DTO} contains unsupported keys: {}",
                unknown.join(", ")
            ));
        }
        let Some(schema_version) = data.get("schema_version") else {
            return fail(format!("{DTO} requires 'schema_version'"));
        };
        let Json::Str(schema_version) = schema_version else {
            return fail(format!("{DTO} field 'schema_version' must be a string"));
        };
        let sample_rate_hz = optional_int(data, "sample_rate_hz", 16_000)?;
        let channel_count = optional_int(data, "channel_count", 1)?;
        let pitch_floor_hz = optional_number(data, "pitch_floor_hz", 75.0)?;
        let pitch_ceiling_hz = optional_number(data, "pitch_ceiling_hz", 600.0)?;
        let min_level_dbfs = optional_number(data, "min_level_dbfs", DEFAULT_MIN_LEVEL_DBFS)?;
        let enabled_metrics = enabled_metrics(data)?;
        let rolling_window_s = optional_number(data, "rolling_window_s", 2.0)?;
        let packet_duration_s = optional_number(data, "packet_duration_s", 0.020)?;
        let exercise = match data.get("exercise") {
            None | Some(Json::Null) => None,
            Some(value @ Json::Object(_)) => Some(ExerciseConfig::from_wire(value)?),
            Some(_) => return fail(format!("{DTO} field 'exercise' must be an object or null")),
        };

        // __post_init__, in its order.
        if schema_version != REALTIME_CONFIG_SCHEMA {
            return fail(format!("schema_version must be '{REALTIME_CONFIG_SCHEMA}'"));
        }
        if !(8_000..=192_000).contains(&sample_rate_hz) {
            return fail("sample_rate_hz must be between 8000 and 192000");
        }
        if !(1..=2).contains(&channel_count) {
            return fail("channel_count must be 1 or 2");
        }
        if pitch_floor_hz <= 0.0 {
            return fail("pitch_floor_hz must be positive");
        }
        if pitch_ceiling_hz <= 0.0 {
            return fail("pitch_ceiling_hz must be positive");
        }
        if pitch_floor_hz >= pitch_ceiling_hz {
            return fail("pitch_floor_hz must be lower than pitch_ceiling_hz");
        }
        if !(-120.0..=0.0).contains(&min_level_dbfs) {
            return fail("min_level_dbfs must be between -120 and 0 dBFS");
        }
        let rolling_window_s = validate_duration("rolling_window_s", rolling_window_s, 0.1, 30.0)?;
        let packet_duration_s =
            validate_duration("packet_duration_s", packet_duration_s, 0.01, 1.0)?;
        if packet_duration_s > rolling_window_s {
            return fail("packet_duration_s must not exceed rolling_window_s");
        }
        if exercise.as_ref().is_some_and(|exercise| {
            exercise.definition.metric == ExerciseMetric::FormantDispersionHz
                && !enabled_metrics.contains(&"resonance")
        }) {
            return fail("resonance exercises require 'resonance' in enabled_metrics");
        }
        Ok(Self {
            sample_rate_hz: sample_rate_hz as u32,
            channel_count: channel_count as u32,
            pitch_floor_hz,
            pitch_ceiling_hz,
            min_level_dbfs,
            enabled_metrics,
            rolling_window_s,
            packet_duration_s,
            exercise,
        })
    }

    /// Whether `metric` is in `enabled_metrics`.
    pub fn enabled(&self, metric: &str) -> bool {
        self.enabled_metrics.contains(&metric)
    }

    /// `RealtimeConfig.to_dict()`.
    pub fn to_wire(&self) -> Json {
        let metrics = self.enabled_metrics.iter();
        object([
            ("schema_version", Json::Str(REALTIME_CONFIG_SCHEMA.into())),
            ("sample_rate_hz", Json::Int(self.sample_rate_hz.into())),
            ("channel_count", Json::Int(self.channel_count.into())),
            ("pitch_floor_hz", Json::Float(self.pitch_floor_hz)),
            ("pitch_ceiling_hz", Json::Float(self.pitch_ceiling_hz)),
            ("min_level_dbfs", Json::Float(self.min_level_dbfs)),
            (
                "enabled_metrics",
                Json::Array(metrics.map(|m| Json::Str((*m).into())).collect()),
            ),
            ("rolling_window_s", Json::Float(self.rolling_window_s)),
            ("packet_duration_s", Json::Float(self.packet_duration_s)),
            (
                "exercise",
                self.exercise
                    .as_ref()
                    .map_or(Json::Null, ExerciseConfig::to_wire),
            ),
        ])
    }
}
