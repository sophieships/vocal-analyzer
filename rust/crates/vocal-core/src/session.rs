//! A browser host's PCM frames through the analyzer, with the host's queue state in
//! each packet's status.
//!
//! Port of `BrowserRealtimeSession.accept_pcm` and `accept_pcm_json`
//! (`src/vocal_analyzer/realtime/browser.py`): decode, analyze, then give each packet the
//! status `RealtimeStatus(analysis_latency_ms, queue_depth, dropped_packets,
//! dropped_samples, status_reasons(...))`. The queue values are checked only when a packet
//! is produced, in the reference's order: `status_reasons` compares the queue depth and
//! the dropped packets with 0, then `RealtimeStatus` requires three integers and then
//! three non-negative ones.
//!
//! The reference unpacks the metadata JSON as keyword arguments; the Python errors that
//! raises (`TypeError`s for a non-object, an unknown, repeated or missing key, a
//! non-numeric timestamp, and a comparison of a non-number with 0) are reported here with
//! the same messages as `WireError`s. Two values differ: an integer beyond the 64-bit
//! range is "out of range" here where the reference accepts it as a count or overflows
//! converting it to a timestamp.

use crate::analyzer::StreamingAnalyzer;
use crate::json::{self, Json, WireError};
use crate::packet::{Packet, packets_json};
use crate::transport::{decode_float32_pcm, status_reasons};

type Result<T> = std::result::Result<T, WireError>;

fn fail<T>(message: impl Into<String>) -> Result<T> {
    Err(WireError(message.into()))
}

/// The keyword arguments of `accept_pcm` as the host sent them.
#[derive(Debug, Clone, PartialEq)]
pub struct PcmMeta {
    pub timestamp_s: f64,
    pub queue_depth: Json,
    pub dropped_packets: Json,
    pub dropped_samples: Json,
}

const ACCEPT_PCM: &str = "BrowserRealtimeSession.accept_pcm()";

/// Python's type name for a value `json.loads` returned.
fn type_name(value: &Json) -> &'static str {
    match value {
        Json::Null => "NoneType",
        Json::Bool(_) => "bool",
        Json::Int(_) | Json::BigInt(_) => "int",
        Json::Float(_) => "float",
        Json::Str(_) => "str",
        Json::Array(_) => "list",
        Json::Object(_) => "dict",
    }
}

impl PcmMeta {
    /// `**json.loads(text)` bound to `accept_pcm`'s keyword arguments.
    pub fn from_json(text: &str) -> Result<Self> {
        let data = json::parse(text)?;
        let Json::Object(entries) = &data else {
            return fail(format!(
                "vocal_analyzer.realtime.browser.{ACCEPT_PCM} argument after ** must be a \
                 mapping, not {}",
                type_name(&data)
            ));
        };
        for (key, _) in entries {
            match key.as_str() {
                "timestamp_s" | "queue_depth" | "dropped_packets" | "dropped_samples" => {}
                "self" | "pcm" => {
                    return fail(format!(
                        "{ACCEPT_PCM} got multiple values for argument '{key}'"
                    ));
                }
                _ => {
                    return fail(format!(
                        "{ACCEPT_PCM} got an unexpected keyword argument '{key}'"
                    ));
                }
            }
        }
        let timestamp_s = match data.get("timestamp_s") {
            None => {
                return fail(format!(
                    "{ACCEPT_PCM} missing 1 required keyword-only argument: 'timestamp_s'"
                ));
            }
            Some(Json::Bool(value)) => f64::from(u8::from(*value)),
            Some(Json::Int(value)) => *value as f64,
            Some(Json::Float(value)) => *value,
            Some(Json::BigInt(_)) => return fail("timestamp_s is out of range"),
            Some(other) => return fail(format!("must be real number, not {}", type_name(other))),
        };
        let count = |key: &str| data.get(key).cloned().unwrap_or(Json::Int(0));
        Ok(Self {
            timestamp_s,
            queue_depth: count("queue_depth"),
            dropped_packets: count("dropped_packets"),
            dropped_samples: count("dropped_samples"),
        })
    }
}

/// `value > 0` for a keyword argument.
fn is_positive(value: &Json) -> Result<bool> {
    match value {
        Json::Bool(value) => Ok(*value),
        Json::Int(value) => Ok(*value > 0),
        Json::BigInt(digits) => Ok(!digits.starts_with('-')),
        Json::Float(value) => Ok(*value > 0.0),
        other => fail(format!(
            "'>' not supported between instances of '{}' and 'int'",
            type_name(other)
        )),
    }
}

/// `_validate_strict_int`, then the non-negative check, for one count.
fn strict_int(name: &str, value: &Json) -> Result<i64> {
    match value {
        Json::Int(value) => Ok(*value),
        Json::BigInt(_) => fail(format!("{name} is out of range")),
        _ => fail(format!("{name} must be an integer")),
    }
}

/// `accept_pcm`: decode one frame, analyze it, and rewrite each packet's status.
pub fn accept_pcm(
    analyzer: &mut StreamingAnalyzer,
    pcm: &[u8],
    meta: &PcmMeta,
    clock: &mut dyn FnMut() -> f64,
) -> Result<Vec<Packet>> {
    let config = analyzer.config();
    let (rate, channels) = (config.sample_rate_hz, config.channel_count as usize);
    let samples = decode_float32_pcm(pcm, channels)?;
    let mut packets = analyzer.accept_samples(&samples, rate, meta.timestamp_s, clock)?;
    for packet in &mut packets {
        let backpressure = is_positive(&meta.queue_depth)?;
        let dropped = is_positive(&meta.dropped_packets)?;
        let reasons = status_reasons(
            &packet.status.reasons,
            i64::from(backpressure),
            i64::from(dropped),
        );
        let counts = [
            ("queue_depth", &meta.queue_depth),
            ("dropped_packets", &meta.dropped_packets),
            ("dropped_samples", &meta.dropped_samples),
        ];
        let mut values = [0_i64; 3];
        for (slot, (name, value)) in values.iter_mut().zip(counts) {
            *slot = strict_int(name, value)?;
        }
        for (value, (name, _)) in values.iter().zip(counts) {
            if *value < 0 {
                return fail(format!("{name} must be non-negative"));
            }
        }
        packet.status.queue_depth = values[0];
        packet.status.dropped_packets = values[1];
        packet.status.dropped_samples = values[2];
        packet.status.reasons = reasons;
    }
    Ok(packets)
}

/// `accept_pcm_json`: `json.dumps(accept_pcm(pcm, **json.loads(meta_json)),
/// allow_nan=False)`.
pub fn accept_pcm_json(
    analyzer: &mut StreamingAnalyzer,
    pcm: &[u8],
    meta_json: &str,
    clock: &mut dyn FnMut() -> f64,
) -> Result<String> {
    let meta = PcmMeta::from_json(meta_json)?;
    packets_json(&accept_pcm(analyzer, pcm, &meta, clock)?)
}
