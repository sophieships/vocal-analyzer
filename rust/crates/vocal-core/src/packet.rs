//! A live packet and its wire form.
//!
//! Port of `RealtimeInputMetrics`, `RealtimeFrameMetrics`, `RealtimeStatus` and
//! `RealtimePacket` (`src/vocal_analyzer/realtime/models.py`) and of the `to_dict` of
//! every model a packet holds. `to_json` is `json.dumps(packet.to_dict(),
//! allow_nan=False)`, keys in each `to_dict`'s order. Each realtime model passes its
//! floats through `_validate_finite`, which reads `-0.0` as `0.0`; the exercise score's
//! model (`exercises/models.py`) does not, so its floats are written as computed.

use crate::exercise_scoring::ExerciseFrameScore;
use crate::json::{Json, WireError, object};
use crate::levels::LevelMetrics;
use crate::pitch::PitchEstimate;
use crate::quality::RealtimeQualityEstimate;
use crate::resonance::RealtimeResonanceEstimate;
use crate::resonance_scale_stream::RealtimeResonanceScaleEstimate;
use crate::rolling_stats::RealtimeRollingMetrics;
use crate::sibilants::RealtimeSibilantEstimate;

pub const REALTIME_PACKET_SCHEMA: &str = "realtime-packet-v2";

/// `RealtimeInputMetrics`: the hop's levels.
#[derive(Debug, Clone, PartialEq)]
pub struct InputMetrics {
    pub sample_count: usize,
    pub duration_s: f64,
    pub rms: f64,
    pub peak: f64,
    pub clipping_fraction: f64,
    pub is_silence: bool,
}

/// `RealtimeFrameMetrics`: the hop's pitch and levels.
#[derive(Debug, Clone, PartialEq)]
pub struct FrameMetrics {
    pub timestamp_s: f64,
    pub duration_s: f64,
    pub voiced: bool,
    pub confidence: &'static str,
    pub reasons: Vec<&'static str>,
    pub f0_hz: Option<f64>,
    pub rms_dbfs: Option<f64>,
    pub peak_dbfs: Option<f64>,
    pub clipping_fraction: f64,
}

/// `RealtimeStatus`: transport and worker status.
#[derive(Debug, Clone, PartialEq)]
pub struct Status {
    pub analysis_latency_ms: f64,
    pub queue_depth: i64,
    pub dropped_packets: i64,
    pub dropped_samples: i64,
    pub reasons: Vec<&'static str>,
}

/// `RealtimePacket`.
#[derive(Debug, Clone, PartialEq)]
pub struct Packet {
    pub packet_index: u64,
    pub timestamp_s: f64,
    pub input: InputMetrics,
    pub frame: FrameMetrics,
    pub rolling: Option<RealtimeRollingMetrics>,
    pub sibilants: Option<RealtimeSibilantEstimate>,
    pub quality: Option<RealtimeQualityEstimate>,
    pub resonance: Option<RealtimeResonanceEstimate>,
    pub resonance_scale: Option<RealtimeResonanceScaleEstimate>,
    pub exercise: Option<ExerciseFrameScore>,
    pub status: Status,
}

/// A realtime model's float after `_validate_finite`.
fn real(value: f64) -> Json {
    Json::Float(if value == 0.0 { 0.0 } else { value })
}

fn optional_real(value: Option<f64>) -> Json {
    value.map_or(Json::Null, real)
}

fn text(value: &str) -> Json {
    Json::Str(value.to_owned())
}

fn reasons(values: &[&str]) -> Json {
    Json::Array(values.iter().map(|value| text(value)).collect())
}

fn count(value: impl Copy + TryInto<i64> + ToString) -> Json {
    match value.try_into() {
        Ok(n) => Json::Int(n),
        Err(_) => Json::BigInt(value.to_string()),
    }
}

impl InputMetrics {
    pub fn to_wire(&self) -> Json {
        object([
            ("sample_count", count(self.sample_count)),
            ("duration_s", real(self.duration_s)),
            ("rms", real(self.rms)),
            ("peak", real(self.peak)),
            ("clipping_fraction", real(self.clipping_fraction)),
            ("is_silence", Json::Bool(self.is_silence)),
        ])
    }
}

impl FrameMetrics {
    pub fn from_levels_and_pitch(
        timestamp_s: f64,
        duration_s: f64,
        levels: &LevelMetrics,
        pitch: Option<&PitchEstimate>,
    ) -> Self {
        let mut frame = Self {
            timestamp_s,
            duration_s,
            voiced: false,
            confidence: "unavailable",
            reasons: vec!["final_only"],
            f0_hz: None,
            rms_dbfs: levels.rms_dbfs,
            peak_dbfs: levels.peak_dbfs,
            clipping_fraction: levels.clipping_fraction,
        };
        let Some(pitch) = pitch else {
            return frame;
        };
        frame.reasons = vec!["live_preview"];
        if pitch.prior_override && pitch.voiced {
            frame.reasons.push("pitch_ambiguous");
        }
        if levels.clipping_fraction > 0.0 {
            frame.reasons.push("clipping_detected");
        }
        if !pitch.voiced {
            frame.reasons.push("insufficient_signal");
        }
        frame.voiced = pitch.voiced;
        frame.confidence = if !pitch.voiced {
            "unavailable"
        } else if pitch.confidence >= 0.70 {
            "high"
        } else if pitch.confidence >= 0.40 {
            "moderate"
        } else {
            "low"
        };
        frame.f0_hz = pitch.f0_hz;
        frame
    }

    pub fn to_wire(&self) -> Json {
        object([
            ("timestamp_s", real(self.timestamp_s)),
            ("duration_s", real(self.duration_s)),
            ("voiced", Json::Bool(self.voiced)),
            ("confidence", text(self.confidence)),
            ("reasons", reasons(&self.reasons)),
            ("f0_hz", optional_real(self.f0_hz)),
            ("rms_dbfs", optional_real(self.rms_dbfs)),
            ("peak_dbfs", optional_real(self.peak_dbfs)),
            ("clipping_fraction", real(self.clipping_fraction)),
        ])
    }
}

impl Status {
    pub fn to_wire(&self) -> Json {
        object([
            ("analysis_latency_ms", real(self.analysis_latency_ms)),
            ("queue_depth", Json::Int(self.queue_depth)),
            ("dropped_packets", Json::Int(self.dropped_packets)),
            ("dropped_samples", Json::Int(self.dropped_samples)),
            ("reasons", reasons(&self.reasons)),
        ])
    }
}

fn rolling_wire(rolling: &RealtimeRollingMetrics) -> Json {
    object([
        ("window_duration_s", real(rolling.window_duration_s)),
        ("confidence", text(rolling.confidence)),
        ("reasons", reasons(&rolling.reasons)),
        ("median_f0_hz", optional_real(rolling.median_f0_hz)),
        ("p5_f0_hz", optional_real(rolling.p5_f0_hz)),
        ("p25_f0_hz", optional_real(rolling.p25_f0_hz)),
        ("p75_f0_hz", optional_real(rolling.p75_f0_hz)),
        ("p95_f0_hz", optional_real(rolling.p95_f0_hz)),
        ("iqr_f0_hz", optional_real(rolling.iqr_f0_hz)),
        (
            "std_dev_semitones",
            optional_real(rolling.std_dev_semitones),
        ),
        (
            "pitch_dynamism_quotient",
            optional_real(rolling.pitch_dynamism_quotient),
        ),
        (
            "percentage_voiced",
            optional_real(rolling.percentage_voiced),
        ),
    ])
}

fn sibilants_wire(sibilants: &RealtimeSibilantEstimate) -> Json {
    object([
        ("confidence", text(sibilants.confidence)),
        ("reasons", reasons(sibilants.reasons)),
        (
            "center_of_gravity_hz",
            optional_real(sibilants.center_of_gravity_hz),
        ),
        ("spread_hz", optional_real(sibilants.spread_hz)),
        ("skewness", optional_real(sibilants.skewness)),
        ("kurtosis", optional_real(sibilants.kurtosis)),
        ("segment_count", count(sibilants.segment_count)),
        ("total_duration_s", real(sibilants.total_duration_s)),
    ])
}

fn quality_wire(quality: &RealtimeQualityEstimate) -> Json {
    object([
        ("confidence", text(quality.confidence)),
        ("reasons", reasons(quality.reasons)),
        ("periodicity", optional_real(quality.periodicity)),
        ("brightness", optional_real(quality.brightness)),
        (
            "spectral_slope_db_per_octave",
            optional_real(quality.spectral_slope_db_per_octave),
        ),
    ])
}

fn resonance_wire(resonance: &RealtimeResonanceEstimate) -> Json {
    object([
        ("confidence", text(resonance.confidence)),
        ("reasons", reasons(&resonance.reasons)),
        ("f1_median_hz", optional_real(resonance.f1_median_hz)),
        ("f2_median_hz", optional_real(resonance.f2_median_hz)),
        ("f3_median_hz", optional_real(resonance.f3_median_hz)),
        (
            "formant_dispersion_hz",
            optional_real(resonance.formant_dispersion_hz),
        ),
    ])
}

fn resonance_scale_wire(estimate: &RealtimeResonanceScaleEstimate) -> Json {
    object([
        ("confidence", text(estimate.confidence)),
        ("reasons", reasons(&estimate.reasons)),
        ("scale", optional_real(estimate.scale)),
        ("uncertainty_pct", optional_real(estimate.uncertainty_pct)),
        ("voiced_s", real(estimate.voiced_s)),
        ("template_variety", optional_real(estimate.template_variety)),
        ("margin", optional_real(estimate.margin)),
        ("fit_rms_db", optional_real(estimate.fit_rms_db)),
    ])
}

/// `ExerciseFrameScore.to_dict()`: its floats are written as computed.
fn exercise_wire(score: &ExerciseFrameScore) -> Json {
    let optional = |value: Option<f64>| value.map_or(Json::Null, Json::Float);
    object([
        ("schema_version", text(score.schema_version)),
        ("exercise_id", text(&score.exercise_id)),
        ("timestamp_s", Json::Float(score.timestamp_s)),
        ("metric", text(score.metric)),
        ("target_value", optional(score.target_value)),
        ("observed_value", optional(score.observed_value)),
        ("error", optional(score.error)),
        ("error_unit", text(score.error_unit)),
        ("reason", score.reason.map_or(Json::Null, text)),
        ("within_target", Json::Bool(score.within_target)),
        ("score", Json::Float(score.score)),
        ("reasons", reasons(&score.reasons)),
    ])
}

impl Packet {
    /// `RealtimePacket.to_dict()`.
    pub fn to_wire(&self) -> Json {
        let mut fields = vec![
            ("schema_version", text(REALTIME_PACKET_SCHEMA)),
            ("packet_index", count(self.packet_index)),
            ("timestamp_s", real(self.timestamp_s)),
            ("input", self.input.to_wire()),
            ("frame", self.frame.to_wire()),
            (
                "rolling",
                self.rolling.as_ref().map_or(Json::Null, rolling_wire),
            ),
            (
                "sibilants",
                self.sibilants.as_ref().map_or(Json::Null, sibilants_wire),
            ),
            (
                "quality",
                self.quality.as_ref().map_or(Json::Null, quality_wire),
            ),
            (
                "resonance",
                self.resonance.as_ref().map_or(Json::Null, resonance_wire),
            ),
            (
                "exercise",
                self.exercise.as_ref().map_or(Json::Null, exercise_wire),
            ),
            ("status", self.status.to_wire()),
        ];
        if let Some(resonance_scale) = self.resonance_scale.as_ref() {
            fields.push(("resonance_scale", resonance_scale_wire(resonance_scale)));
        }
        Json::Object(
            fields
                .into_iter()
                .map(|(key, value)| (key.to_owned(), value))
                .collect(),
        )
    }
}

/// `json.dumps([packet.to_dict() for packet in packets], allow_nan=False)`.
///
/// # Errors
/// Rejects a non-finite float in any packet.
pub fn packets_json(packets: &[Packet]) -> Result<String, WireError> {
    Json::Array(packets.iter().map(Packet::to_wire).collect()).dump(false)
}
