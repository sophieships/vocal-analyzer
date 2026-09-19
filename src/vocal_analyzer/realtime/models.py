"""Public DTOs for transient realtime preview data."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from math import isfinite
from typing import Any, Final, Literal, TypeAlias

from vocal_analyzer.exercises.models import ExerciseDefinition, ExerciseFrameScore

REALTIME_CONFIG_SCHEMA: Final[str] = "realtime-config-v1"
REALTIME_PACKET_SCHEMA: Final[str] = "realtime-packet-v2"
# Wire ``type`` for the frame that coalesces one drain's packets into a single
# WebSocket send (see ``web.realtime_api._send_session_packets``). The payload
# is ``{"type": REALTIME_PACKET_BATCH_TYPE, "packets": [packet.to_dict(), ...]}``;
# the client fans it back out to per-packet ``onPacket`` callbacks.
REALTIME_PACKET_BATCH_TYPE: Final[str] = "packet_batch"

# Voicing level gate: frames whose pitch-window RMS sits below this never read
# as voiced. -50 dBFS is chosen perceptually — steady room noise (fans, air
# filters, HVAC) at a typical desk mic lands around -65..-55 dBFS yet is
# periodic enough to pass an autocorrelation confidence gate, while
# conversational speech RMS sits near -30..-15 dBFS. -50 keeps ~10 dB of
# margin over that noise and ~20 dB under quiet speech. Lower values loosen
# the gate for unusual setups, but the estimators clamp their own floor at
# -80 dBFS (1e-4 linear RMS), so settings below -80 are equivalent to -80 —
# the gate can be loosened, never fully disabled.
DEFAULT_MIN_LEVEL_DBFS: Final[float] = -50.0

RealtimeConfidenceLabel: TypeAlias = Literal[
    "high",
    "moderate",
    "low",
    "unavailable",
]
VALID_REALTIME_CONFIDENCE_LABELS: Final[tuple[RealtimeConfidenceLabel, ...]] = (
    "high",
    "moderate",
    "low",
    "unavailable",
)

RealtimeReasonCode: TypeAlias = Literal[
    "live_preview",
    "pitch_ambiguous",
    "trailing_window",
    "warming_up",
    "insufficient_signal",
    "insufficient_voiced_frames",
    "clipping_detected",
    "low_snr",
    "queue_backpressure",
    "dropped_packets",
    "final_only",
    "experimental",
]
REALTIME_REASON_CODES: Final[tuple[RealtimeReasonCode, ...]] = (
    "live_preview",
    "pitch_ambiguous",
    "trailing_window",
    "warming_up",
    "insufficient_signal",
    "insufficient_voiced_frames",
    "clipping_detected",
    "low_snr",
    "queue_backpressure",
    "dropped_packets",
    "final_only",
    "experimental",
)

RealtimeMetricName: TypeAlias = Literal[
    "levels",
    "pitch",
    "rolling_pitch",
    "sibilants",
    "quality",
    "resonance",
]
VALID_REALTIME_METRICS: Final[tuple[RealtimeMetricName, ...]] = (
    "levels",
    "pitch",
    "rolling_pitch",
    "sibilants",
    "quality",
    "resonance",
)
_DEFAULT_ENABLED_METRICS: Final[tuple[RealtimeMetricName, ...]] = (
    "levels",
    "pitch",
    "rolling_pitch",
    "sibilants",
    "quality",
)


def _validate_finite(name: str, value: Any) -> float:
    if isinstance(value, bool | str | bytes):
        raise ValueError(f"{name} must be numeric")
    try:
        numeric = float(value)
    except OverflowError as exc:
        raise ValueError(f"{name} must be finite") from exc
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be numeric") from exc
    if not isfinite(numeric):
        raise ValueError(f"{name} must be finite")
    return 0.0 if numeric == 0 else numeric


def _validate_non_negative(name: str, value: float) -> float:
    value = _validate_finite(name, value)
    if value < 0:
        raise ValueError(f"{name} must be non-negative")
    return value


def _validate_positive(name: str, value: float) -> float:
    value = _validate_finite(name, value)
    if value <= 0:
        raise ValueError(f"{name} must be positive")
    return value


def _validate_probability(name: str, value: float) -> float:
    value = _validate_finite(name, value)
    if not 0.0 <= value <= 1.0:
        raise ValueError(f"{name} must be between 0.0 and 1.0")
    return value


def _validate_strict_int(name: str, value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer")
    return value


def _validate_bool(name: str, value: Any) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{name} must be a boolean")
    return value


def _validate_confidence(value: str) -> RealtimeConfidenceLabel:
    if value not in VALID_REALTIME_CONFIDENCE_LABELS:
        raise ValueError(
            "confidence must be one of "
            + ", ".join(repr(label) for label in VALID_REALTIME_CONFIDENCE_LABELS)
        )
    return value


def _coerce_reasons(reasons: Iterable[str]) -> tuple[RealtimeReasonCode, ...]:
    if reasons is None or isinstance(reasons, str | bytes) or not isinstance(reasons, Iterable):
        raise ValueError("reasons must be an array of reason codes")
    coerced: list[RealtimeReasonCode] = []
    for reason in reasons:
        if reason not in REALTIME_REASON_CODES:
            raise ValueError(
                "reason codes must be one of "
                + ", ".join(repr(code) for code in REALTIME_REASON_CODES)
            )
        coerced.append(reason)
    return tuple(coerced)


def _coerce_enabled_metrics(metrics: Iterable[str]) -> tuple[RealtimeMetricName, ...]:
    if metrics is None or isinstance(metrics, str | bytes) or not isinstance(metrics, Iterable):
        raise ValueError("enabled_metrics must be an array of metric names")
    coerced: list[RealtimeMetricName] = []
    for metric in metrics:
        if not isinstance(metric, str):
            raise ValueError("enabled_metrics must contain strings")
        if metric not in VALID_REALTIME_METRICS:
            raise ValueError(
                "enabled_metrics contains unsupported metrics: "
                + ", ".join(repr(name) for name in VALID_REALTIME_METRICS)
            )
        coerced.append(metric)
    return tuple(coerced)


def _reject_unknown_keys(
    dto_name: str,
    data: Mapping[str, Any],
    allowed_keys: set[str],
) -> None:
    unknown = sorted(set(data) - allowed_keys)
    if unknown:
        raise ValueError(f"{dto_name} contains unsupported keys: " + ", ".join(unknown))


def _require_wire_key(dto_name: str, data: Mapping[str, Any], key: str) -> None:
    if key not in data:
        raise ValueError(f"{dto_name} requires {key!r}")


def _require_wire_keys(
    dto_name: str,
    data: Mapping[str, Any],
    keys: Iterable[str],
) -> None:
    for key in keys:
        _require_wire_key(dto_name, data, key)


def _require_string(dto_name: str, data: Mapping[str, Any], key: str) -> str:
    _require_wire_key(dto_name, data, key)
    value = data[key]
    if not isinstance(value, str):
        raise ValueError(f"{dto_name} field {key!r} must be a string")
    return value


def _require_int(dto_name: str, data: Mapping[str, Any], key: str) -> int:
    _require_wire_key(dto_name, data, key)
    return _validate_strict_int(f"{dto_name} field {key!r}", data[key])


def _optional_int(
    dto_name: str,
    data: Mapping[str, Any],
    key: str,
    default: int,
) -> int:
    if key not in data:
        return default
    return _require_int(dto_name, data, key)


def _require_bool(dto_name: str, data: Mapping[str, Any], key: str) -> bool:
    _require_wire_key(dto_name, data, key)
    return _validate_bool(f"{dto_name} field {key!r}", data[key])


def _optional_bool(
    dto_name: str,
    data: Mapping[str, Any],
    key: str,
    default: bool,
) -> bool:
    if key not in data:
        return default
    return _require_bool(dto_name, data, key)


def _require_number(dto_name: str, data: Mapping[str, Any], key: str) -> float:
    _require_wire_key(dto_name, data, key)
    try:
        return _validate_finite(key, data[key])
    except ValueError as exc:
        raise ValueError(f"{dto_name} field {key!r}: {exc}") from exc


def _optional_number(
    dto_name: str,
    data: Mapping[str, Any],
    key: str,
    default: float,
) -> float:
    if key not in data:
        return default
    return _require_number(dto_name, data, key)


def _require_mapping(
    dto_name: str,
    data: Mapping[str, Any],
    key: str,
) -> Mapping[str, Any]:
    _require_wire_key(dto_name, data, key)
    value = data[key]
    if not isinstance(value, Mapping):
        raise ValueError(f"{dto_name} field {key!r} must be an object")
    return value


def _optional_mapping(
    dto_name: str,
    data: Mapping[str, Any],
    key: str,
) -> Mapping[str, Any] | None:
    value = data.get(key)
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise ValueError(f"{dto_name} field {key!r} must be an object or null")
    return value


def _optional_string_sequence(
    dto_name: str,
    data: Mapping[str, Any],
    key: str,
    default: tuple[str, ...],
) -> tuple[str, ...]:
    if key not in data:
        return default
    value = data[key]
    if value is None or not isinstance(value, list | tuple):
        raise ValueError(f"{dto_name} field {key!r} must be an array")
    items = tuple(value)
    if not all(isinstance(item, str) for item in items):
        raise ValueError(f"{dto_name} field {key!r} must contain strings")
    return items


def _optional_float(name: str, value: Any) -> float | None:
    if value is None:
        return None
    return _validate_finite(name, value)


def _optional_non_negative(name: str, value: Any) -> float | None:
    if value is None:
        return None
    return _validate_non_negative(name, value)


def _require_nested(name: str, value: Any, expected: type) -> None:
    if not isinstance(value, expected):
        raise ValueError(f"{name} must be a {expected.__name__}")


def _optional_nested(name: str, value: Any, expected: type) -> None:
    if value is not None and not isinstance(value, expected):
        raise ValueError(f"{name} must be a {expected.__name__} or None")


@dataclass(frozen=True)
class RealtimeConfig:
    """Client-selected realtime analysis settings.

    ``enabled_metrics=()`` is valid for transport/recorder-only tests that
    should accept PCM without running preview metric modules.
    """

    sample_rate_hz: int = 16_000
    channel_count: int = 1
    pitch_floor_hz: float = 75.0
    pitch_ceiling_hz: float = 600.0
    min_level_dbfs: float = DEFAULT_MIN_LEVEL_DBFS
    enabled_metrics: tuple[RealtimeMetricName, ...] = _DEFAULT_ENABLED_METRICS
    rolling_window_s: float = 2.0
    packet_duration_s: float = 0.020
    exercise: ExerciseDefinition | None = None
    schema_version: str = REALTIME_CONFIG_SCHEMA

    def __post_init__(self) -> None:
        if self.schema_version != REALTIME_CONFIG_SCHEMA:
            raise ValueError(f"schema_version must be {REALTIME_CONFIG_SCHEMA!r}")
        sample_rate_hz = _validate_strict_int("sample_rate_hz", self.sample_rate_hz)
        channel_count = _validate_strict_int("channel_count", self.channel_count)
        if not 8_000 <= sample_rate_hz <= 192_000:
            raise ValueError("sample_rate_hz must be between 8000 and 192000")
        if not 1 <= channel_count <= 2:
            raise ValueError("channel_count must be 1 or 2")
        floor = _validate_positive("pitch_floor_hz", self.pitch_floor_hz)
        ceiling = _validate_positive("pitch_ceiling_hz", self.pitch_ceiling_hz)
        if floor >= ceiling:
            raise ValueError("pitch_floor_hz must be lower than pitch_ceiling_hz")
        min_level_dbfs = _validate_finite("min_level_dbfs", self.min_level_dbfs)
        if not -120.0 <= min_level_dbfs <= 0.0:
            raise ValueError("min_level_dbfs must be between -120 and 0 dBFS")
        object.__setattr__(self, "min_level_dbfs", min_level_dbfs)
        enabled_metrics = _coerce_enabled_metrics(self.enabled_metrics)
        object.__setattr__(self, "sample_rate_hz", sample_rate_hz)
        object.__setattr__(self, "channel_count", channel_count)
        object.__setattr__(self, "pitch_floor_hz", floor)
        object.__setattr__(self, "pitch_ceiling_hz", ceiling)
        object.__setattr__(self, "enabled_metrics", enabled_metrics)
        object.__setattr__(
            self,
            "rolling_window_s",
            _validate_duration("rolling_window_s", self.rolling_window_s, 0.1, 30.0),
        )
        packet_duration_s = _validate_duration(
            "packet_duration_s", self.packet_duration_s, 0.01, 1.0
        )
        if packet_duration_s > self.rolling_window_s:
            raise ValueError("packet_duration_s must not exceed rolling_window_s")
        object.__setattr__(self, "packet_duration_s", packet_duration_s)
        if self.exercise is not None and not isinstance(self.exercise, ExerciseDefinition):
            raise ValueError("exercise must be an ExerciseDefinition or None")
        if (
            self.exercise is not None
            and self.exercise.metric == "formant_dispersion_hz"
            and "resonance" not in enabled_metrics
        ):
            raise ValueError("resonance exercises require 'resonance' in enabled_metrics")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "sample_rate_hz": self.sample_rate_hz,
            "channel_count": self.channel_count,
            "pitch_floor_hz": self.pitch_floor_hz,
            "pitch_ceiling_hz": self.pitch_ceiling_hz,
            "min_level_dbfs": self.min_level_dbfs,
            "enabled_metrics": list(self.enabled_metrics),
            "rolling_window_s": self.rolling_window_s,
            "packet_duration_s": self.packet_duration_s,
            "exercise": self.exercise.to_dict() if self.exercise is not None else None,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RealtimeConfig:
        _reject_unknown_keys(
            "RealtimeConfig",
            data,
            {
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
            },
        )
        _require_wire_key("RealtimeConfig", data, "schema_version")
        return cls(
            schema_version=_require_string("RealtimeConfig", data, "schema_version"),
            sample_rate_hz=_optional_int("RealtimeConfig", data, "sample_rate_hz", 16_000),
            channel_count=_optional_int("RealtimeConfig", data, "channel_count", 1),
            pitch_floor_hz=_optional_number(
                "RealtimeConfig",
                data,
                "pitch_floor_hz",
                75.0,
            ),
            pitch_ceiling_hz=_optional_number(
                "RealtimeConfig",
                data,
                "pitch_ceiling_hz",
                600.0,
            ),
            min_level_dbfs=_optional_number(
                "RealtimeConfig",
                data,
                "min_level_dbfs",
                DEFAULT_MIN_LEVEL_DBFS,
            ),
            enabled_metrics=_coerce_enabled_metrics(
                _optional_string_sequence(
                    "RealtimeConfig",
                    data,
                    "enabled_metrics",
                    _DEFAULT_ENABLED_METRICS,
                )
            ),
            rolling_window_s=_optional_number("RealtimeConfig", data, "rolling_window_s", 2.0),
            packet_duration_s=_optional_number(
                "RealtimeConfig",
                data,
                "packet_duration_s",
                0.020,
            ),
            exercise=(
                ExerciseDefinition.from_dict(exercise_data)
                if (exercise_data := _optional_mapping("RealtimeConfig", data, "exercise"))
                is not None
                else None
            ),
        )


@dataclass(frozen=True)
class RealtimeInputMetrics:
    """Immediate audio-input measurements for a packet."""

    sample_count: int
    duration_s: float
    rms: float
    peak: float
    clipping_fraction: float
    is_silence: bool = False

    def __post_init__(self) -> None:
        sample_count = _validate_strict_int("sample_count", self.sample_count)
        if sample_count < 0:
            raise ValueError("sample_count must be non-negative")
        object.__setattr__(self, "sample_count", sample_count)
        object.__setattr__(
            self,
            "duration_s",
            _validate_non_negative("duration_s", self.duration_s),
        )
        object.__setattr__(self, "rms", _validate_non_negative("rms", self.rms))
        object.__setattr__(self, "peak", _validate_non_negative("peak", self.peak))
        object.__setattr__(
            self,
            "clipping_fraction",
            _validate_probability("clipping_fraction", self.clipping_fraction),
        )
        object.__setattr__(self, "is_silence", _validate_bool("is_silence", self.is_silence))

    def to_dict(self) -> dict[str, Any]:
        return {
            "sample_count": self.sample_count,
            "duration_s": self.duration_s,
            "rms": self.rms,
            "peak": self.peak,
            "clipping_fraction": self.clipping_fraction,
            "is_silence": self.is_silence,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RealtimeInputMetrics:
        _reject_unknown_keys(
            "RealtimeInputMetrics",
            data,
            {
                "sample_count",
                "duration_s",
                "rms",
                "peak",
                "clipping_fraction",
                "is_silence",
            },
        )
        _require_wire_keys(
            "RealtimeInputMetrics",
            data,
            ("sample_count", "duration_s", "rms", "peak", "clipping_fraction"),
        )
        return cls(
            sample_count=_require_int("RealtimeInputMetrics", data, "sample_count"),
            duration_s=_require_number("RealtimeInputMetrics", data, "duration_s"),
            rms=_require_number("RealtimeInputMetrics", data, "rms"),
            peak=_require_number("RealtimeInputMetrics", data, "peak"),
            clipping_fraction=_require_number(
                "RealtimeInputMetrics",
                data,
                "clipping_fraction",
            ),
            is_silence=_optional_bool(
                "RealtimeInputMetrics",
                data,
                "is_silence",
                False,
            ),
        )


@dataclass(frozen=True)
class RealtimeFrameMetrics:
    """One live frame of level, voicing, and preview pitch data."""

    timestamp_s: float
    duration_s: float
    voiced: bool
    confidence: RealtimeConfidenceLabel
    reasons: tuple[RealtimeReasonCode, ...] = field(default_factory=tuple)
    f0_hz: float | None = None
    rms_dbfs: float | None = None
    peak_dbfs: float | None = None
    clipping_fraction: float = 0.0

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "timestamp_s",
            _validate_non_negative("timestamp_s", self.timestamp_s),
        )
        object.__setattr__(self, "duration_s", _validate_positive("duration_s", self.duration_s))
        object.__setattr__(self, "voiced", _validate_bool("voiced", self.voiced))
        object.__setattr__(self, "confidence", _validate_confidence(self.confidence))
        object.__setattr__(self, "reasons", _coerce_reasons(self.reasons))
        object.__setattr__(self, "f0_hz", _optional_non_negative("f0_hz", self.f0_hz))
        object.__setattr__(self, "rms_dbfs", _optional_float("rms_dbfs", self.rms_dbfs))
        object.__setattr__(
            self,
            "peak_dbfs",
            _optional_float("peak_dbfs", self.peak_dbfs),
        )
        object.__setattr__(
            self,
            "clipping_fraction",
            _validate_probability("clipping_fraction", self.clipping_fraction),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp_s": self.timestamp_s,
            "duration_s": self.duration_s,
            "voiced": self.voiced,
            "confidence": self.confidence,
            "reasons": list(self.reasons),
            "f0_hz": self.f0_hz,
            "rms_dbfs": self.rms_dbfs,
            "peak_dbfs": self.peak_dbfs,
            "clipping_fraction": self.clipping_fraction,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RealtimeFrameMetrics:
        _reject_unknown_keys(
            "RealtimeFrameMetrics",
            data,
            {
                "timestamp_s",
                "duration_s",
                "voiced",
                "confidence",
                "reasons",
                "f0_hz",
                "rms_dbfs",
                "peak_dbfs",
                "clipping_fraction",
            },
        )
        _require_wire_keys(
            "RealtimeFrameMetrics",
            data,
            ("timestamp_s", "duration_s", "voiced", "confidence"),
        )
        return cls(
            timestamp_s=_require_number("RealtimeFrameMetrics", data, "timestamp_s"),
            duration_s=_require_number("RealtimeFrameMetrics", data, "duration_s"),
            voiced=_require_bool("RealtimeFrameMetrics", data, "voiced"),
            confidence=_validate_confidence(
                _require_string("RealtimeFrameMetrics", data, "confidence")
            ),
            reasons=_coerce_reasons(
                _optional_string_sequence("RealtimeFrameMetrics", data, "reasons", ())
            ),
            f0_hz=_optional_non_negative("f0_hz", data.get("f0_hz")),
            rms_dbfs=_optional_float("rms_dbfs", data.get("rms_dbfs")),
            peak_dbfs=_optional_float("peak_dbfs", data.get("peak_dbfs")),
            clipping_fraction=_optional_number(
                "RealtimeFrameMetrics",
                data,
                "clipping_fraction",
                0.0,
            ),
        )


@dataclass(frozen=True)
class RealtimeRollingMetrics:
    """Trailing-window pitch distribution and voicing statistics."""

    window_duration_s: float
    confidence: RealtimeConfidenceLabel
    reasons: tuple[RealtimeReasonCode, ...] = field(default_factory=tuple)
    median_f0_hz: float | None = None
    p5_f0_hz: float | None = None
    p25_f0_hz: float | None = None
    p75_f0_hz: float | None = None
    p95_f0_hz: float | None = None
    iqr_f0_hz: float | None = None
    std_dev_semitones: float | None = None
    pitch_dynamism_quotient: float | None = None
    percentage_voiced: float | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "window_duration_s",
            _validate_positive("window_duration_s", self.window_duration_s),
        )
        object.__setattr__(self, "confidence", _validate_confidence(self.confidence))
        object.__setattr__(self, "reasons", _coerce_reasons(self.reasons))
        for name in (
            "median_f0_hz",
            "p5_f0_hz",
            "p25_f0_hz",
            "p75_f0_hz",
            "p95_f0_hz",
            "iqr_f0_hz",
            "std_dev_semitones",
            "pitch_dynamism_quotient",
        ):
            object.__setattr__(
                self,
                name,
                _optional_non_negative(name, getattr(self, name)),
            )
        if self.percentage_voiced is not None:
            object.__setattr__(
                self,
                "percentage_voiced",
                _validate_probability("percentage_voiced", self.percentage_voiced),
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "window_duration_s": self.window_duration_s,
            "confidence": self.confidence,
            "reasons": list(self.reasons),
            "median_f0_hz": self.median_f0_hz,
            "p5_f0_hz": self.p5_f0_hz,
            "p25_f0_hz": self.p25_f0_hz,
            "p75_f0_hz": self.p75_f0_hz,
            "p95_f0_hz": self.p95_f0_hz,
            "iqr_f0_hz": self.iqr_f0_hz,
            "std_dev_semitones": self.std_dev_semitones,
            "pitch_dynamism_quotient": self.pitch_dynamism_quotient,
            "percentage_voiced": self.percentage_voiced,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RealtimeRollingMetrics:
        _reject_unknown_keys(
            "RealtimeRollingMetrics",
            data,
            {
                "window_duration_s",
                "confidence",
                "reasons",
                "median_f0_hz",
                "p5_f0_hz",
                "p25_f0_hz",
                "p75_f0_hz",
                "p95_f0_hz",
                "iqr_f0_hz",
                "std_dev_semitones",
                "pitch_dynamism_quotient",
                "percentage_voiced",
            },
        )
        _require_wire_keys(
            "RealtimeRollingMetrics",
            data,
            ("window_duration_s", "confidence"),
        )
        return cls(
            window_duration_s=_require_number(
                "RealtimeRollingMetrics",
                data,
                "window_duration_s",
            ),
            confidence=_validate_confidence(
                _require_string("RealtimeRollingMetrics", data, "confidence")
            ),
            reasons=_coerce_reasons(
                _optional_string_sequence("RealtimeRollingMetrics", data, "reasons", ())
            ),
            median_f0_hz=data.get("median_f0_hz"),
            p5_f0_hz=data.get("p5_f0_hz"),
            p25_f0_hz=data.get("p25_f0_hz"),
            p75_f0_hz=data.get("p75_f0_hz"),
            p95_f0_hz=data.get("p95_f0_hz"),
            iqr_f0_hz=data.get("iqr_f0_hz"),
            std_dev_semitones=data.get("std_dev_semitones"),
            pitch_dynamism_quotient=data.get("pitch_dynamism_quotient"),
            percentage_voiced=data.get("percentage_voiced"),
        )


@dataclass(frozen=True)
class RealtimeSibilantEstimate:
    """Rolling aggregate for heuristic sibilant-like fricative candidates."""

    confidence: RealtimeConfidenceLabel
    reasons: tuple[RealtimeReasonCode, ...] = field(default_factory=tuple)
    center_of_gravity_hz: float | None = None
    spread_hz: float | None = None
    skewness: float | None = None
    kurtosis: float | None = None
    segment_count: int = 0
    total_duration_s: float = 0.0

    def __post_init__(self) -> None:
        segment_count = _validate_strict_int("segment_count", self.segment_count)
        if segment_count < 0:
            raise ValueError("segment_count must be non-negative")
        object.__setattr__(self, "segment_count", segment_count)
        object.__setattr__(self, "confidence", _validate_confidence(self.confidence))
        object.__setattr__(self, "reasons", _coerce_reasons(self.reasons))
        for name in ("center_of_gravity_hz", "spread_hz", "skewness", "kurtosis"):
            value = getattr(self, name)
            validate = _optional_non_negative if name.endswith("_hz") else _optional_float
            object.__setattr__(self, name, validate(name, value))
        object.__setattr__(
            self,
            "total_duration_s",
            _validate_non_negative("total_duration_s", self.total_duration_s),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "confidence": self.confidence,
            "reasons": list(self.reasons),
            "center_of_gravity_hz": self.center_of_gravity_hz,
            "spread_hz": self.spread_hz,
            "skewness": self.skewness,
            "kurtosis": self.kurtosis,
            "segment_count": self.segment_count,
            "total_duration_s": self.total_duration_s,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RealtimeSibilantEstimate:
        _reject_unknown_keys(
            "RealtimeSibilantEstimate",
            data,
            {
                "confidence",
                "reasons",
                "center_of_gravity_hz",
                "spread_hz",
                "skewness",
                "kurtosis",
                "segment_count",
                "total_duration_s",
            },
        )
        _require_wire_key("RealtimeSibilantEstimate", data, "confidence")
        return cls(
            confidence=_validate_confidence(
                _require_string("RealtimeSibilantEstimate", data, "confidence")
            ),
            reasons=_coerce_reasons(
                _optional_string_sequence(
                    "RealtimeSibilantEstimate",
                    data,
                    "reasons",
                    (),
                )
            ),
            center_of_gravity_hz=data.get("center_of_gravity_hz"),
            spread_hz=data.get("spread_hz"),
            skewness=data.get("skewness"),
            kurtosis=data.get("kurtosis"),
            segment_count=_optional_int(
                "RealtimeSibilantEstimate",
                data,
                "segment_count",
                0,
            ),
            total_duration_s=_optional_number(
                "RealtimeSibilantEstimate",
                data,
                "total_duration_s",
                0.0,
            ),
        )


@dataclass(frozen=True)
class RealtimeQualityEstimate:
    """Live voice-quality proxy values, not final voice-quality fields."""

    confidence: RealtimeConfidenceLabel
    reasons: tuple[RealtimeReasonCode, ...] = field(default_factory=tuple)
    periodicity: float | None = None
    brightness: float | None = None
    spectral_slope_db_per_octave: float | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "confidence", _validate_confidence(self.confidence))
        object.__setattr__(self, "reasons", _coerce_reasons(self.reasons))
        if self.periodicity is not None:
            object.__setattr__(
                self,
                "periodicity",
                _validate_probability("periodicity", self.periodicity),
            )
        object.__setattr__(
            self,
            "brightness",
            _optional_non_negative("brightness", self.brightness),
        )
        object.__setattr__(
            self,
            "spectral_slope_db_per_octave",
            _optional_float(
                "spectral_slope_db_per_octave",
                self.spectral_slope_db_per_octave,
            ),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "confidence": self.confidence,
            "reasons": list(self.reasons),
            "periodicity": self.periodicity,
            "brightness": self.brightness,
            "spectral_slope_db_per_octave": self.spectral_slope_db_per_octave,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RealtimeQualityEstimate:
        _reject_unknown_keys(
            "RealtimeQualityEstimate",
            data,
            {
                "confidence",
                "reasons",
                "periodicity",
                "brightness",
                "spectral_slope_db_per_octave",
            },
        )
        _require_wire_key("RealtimeQualityEstimate", data, "confidence")
        return cls(
            confidence=_validate_confidence(
                _require_string("RealtimeQualityEstimate", data, "confidence")
            ),
            reasons=_coerce_reasons(
                _optional_string_sequence("RealtimeQualityEstimate", data, "reasons", ())
            ),
            periodicity=data.get("periodicity"),
            brightness=data.get("brightness"),
            spectral_slope_db_per_octave=data.get("spectral_slope_db_per_octave"),
        )


@dataclass(frozen=True)
class RealtimeResonanceEstimate:
    """Experimental live resonance preview values."""

    confidence: RealtimeConfidenceLabel
    reasons: tuple[RealtimeReasonCode, ...] = field(default_factory=tuple)
    f1_median_hz: float | None = None
    f2_median_hz: float | None = None
    f3_median_hz: float | None = None
    formant_dispersion_hz: float | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "confidence", _validate_confidence(self.confidence))
        object.__setattr__(self, "reasons", _coerce_reasons(self.reasons))
        for name in (
            "f1_median_hz",
            "f2_median_hz",
            "f3_median_hz",
            "formant_dispersion_hz",
        ):
            object.__setattr__(
                self,
                name,
                _optional_non_negative(name, getattr(self, name)),
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "confidence": self.confidence,
            "reasons": list(self.reasons),
            "f1_median_hz": self.f1_median_hz,
            "f2_median_hz": self.f2_median_hz,
            "f3_median_hz": self.f3_median_hz,
            "formant_dispersion_hz": self.formant_dispersion_hz,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RealtimeResonanceEstimate:
        _reject_unknown_keys(
            "RealtimeResonanceEstimate",
            data,
            {
                "confidence",
                "reasons",
                "f1_median_hz",
                "f2_median_hz",
                "f3_median_hz",
                "formant_dispersion_hz",
            },
        )
        _require_wire_key("RealtimeResonanceEstimate", data, "confidence")
        return cls(
            confidence=_validate_confidence(
                _require_string("RealtimeResonanceEstimate", data, "confidence")
            ),
            reasons=_coerce_reasons(
                _optional_string_sequence(
                    "RealtimeResonanceEstimate",
                    data,
                    "reasons",
                    (),
                )
            ),
            f1_median_hz=data.get("f1_median_hz"),
            f2_median_hz=data.get("f2_median_hz"),
            f3_median_hz=data.get("f3_median_hz"),
            formant_dispersion_hz=data.get("formant_dispersion_hz"),
        )


@dataclass(frozen=True)
class RealtimeStatus:
    """Transport and worker status attached to a packet."""

    analysis_latency_ms: float = 0.0
    queue_depth: int = 0
    dropped_packets: int = 0
    dropped_samples: int = 0
    reasons: tuple[RealtimeReasonCode, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        queue_depth = _validate_strict_int("queue_depth", self.queue_depth)
        dropped_packets = _validate_strict_int("dropped_packets", self.dropped_packets)
        dropped_samples = _validate_strict_int("dropped_samples", self.dropped_samples)
        if queue_depth < 0:
            raise ValueError("queue_depth must be non-negative")
        if dropped_packets < 0:
            raise ValueError("dropped_packets must be non-negative")
        if dropped_samples < 0:
            raise ValueError("dropped_samples must be non-negative")
        object.__setattr__(self, "queue_depth", queue_depth)
        object.__setattr__(self, "dropped_packets", dropped_packets)
        object.__setattr__(self, "dropped_samples", dropped_samples)
        object.__setattr__(
            self,
            "analysis_latency_ms",
            _validate_non_negative("analysis_latency_ms", self.analysis_latency_ms),
        )
        object.__setattr__(self, "reasons", _coerce_reasons(self.reasons))

    def to_dict(self) -> dict[str, Any]:
        return {
            "analysis_latency_ms": self.analysis_latency_ms,
            "queue_depth": self.queue_depth,
            "dropped_packets": self.dropped_packets,
            "dropped_samples": self.dropped_samples,
            "reasons": list(self.reasons),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RealtimeStatus:
        _reject_unknown_keys(
            "RealtimeStatus",
            data,
            {
                "analysis_latency_ms",
                "queue_depth",
                "dropped_packets",
                "dropped_samples",
                "reasons",
            },
        )
        return cls(
            analysis_latency_ms=_optional_number(
                "RealtimeStatus",
                data,
                "analysis_latency_ms",
                0.0,
            ),
            queue_depth=_optional_int("RealtimeStatus", data, "queue_depth", 0),
            dropped_packets=_optional_int("RealtimeStatus", data, "dropped_packets", 0),
            dropped_samples=_optional_int("RealtimeStatus", data, "dropped_samples", 0),
            reasons=_coerce_reasons(
                _optional_string_sequence("RealtimeStatus", data, "reasons", ())
            ),
        )


@dataclass(frozen=True)
class RealtimePacket:
    """One transient packet emitted by the realtime analyzer."""

    packet_index: int
    timestamp_s: float
    input: RealtimeInputMetrics
    frame: RealtimeFrameMetrics
    rolling: RealtimeRollingMetrics | None = None
    sibilants: RealtimeSibilantEstimate | None = None
    quality: RealtimeQualityEstimate | None = None
    resonance: RealtimeResonanceEstimate | None = None
    exercise: ExerciseFrameScore | None = None
    status: RealtimeStatus = field(default_factory=RealtimeStatus)
    schema_version: str = REALTIME_PACKET_SCHEMA

    def __post_init__(self) -> None:
        if self.schema_version != REALTIME_PACKET_SCHEMA:
            raise ValueError(f"schema_version must be {REALTIME_PACKET_SCHEMA!r}")
        packet_index = _validate_strict_int("packet_index", self.packet_index)
        if packet_index < 0:
            raise ValueError("packet_index must be non-negative")
        object.__setattr__(self, "packet_index", packet_index)
        object.__setattr__(
            self,
            "timestamp_s",
            _validate_non_negative("timestamp_s", self.timestamp_s),
        )
        # Guard producer-built packets: a malformed nested object would
        # otherwise survive construction and only blow up opaquely in
        # ``to_dict()`` when the analyzer/session tries to emit the packet.
        _require_nested("input", self.input, RealtimeInputMetrics)
        _require_nested("frame", self.frame, RealtimeFrameMetrics)
        _require_nested("status", self.status, RealtimeStatus)
        _optional_nested("rolling", self.rolling, RealtimeRollingMetrics)
        _optional_nested("sibilants", self.sibilants, RealtimeSibilantEstimate)
        _optional_nested("quality", self.quality, RealtimeQualityEstimate)
        _optional_nested("resonance", self.resonance, RealtimeResonanceEstimate)
        _optional_nested("exercise", self.exercise, ExerciseFrameScore)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "packet_index": self.packet_index,
            "timestamp_s": self.timestamp_s,
            "input": self.input.to_dict(),
            "frame": self.frame.to_dict(),
            "rolling": self.rolling.to_dict() if self.rolling is not None else None,
            "sibilants": self.sibilants.to_dict() if self.sibilants is not None else None,
            "quality": self.quality.to_dict() if self.quality is not None else None,
            "resonance": self.resonance.to_dict() if self.resonance is not None else None,
            "exercise": self.exercise.to_dict() if self.exercise is not None else None,
            "status": self.status.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RealtimePacket:
        _reject_unknown_keys(
            "RealtimePacket",
            data,
            {
                "schema_version",
                "packet_index",
                "timestamp_s",
                "input",
                "frame",
                "rolling",
                "sibilants",
                "quality",
                "resonance",
                "exercise",
                "status",
            },
        )
        _require_wire_keys(
            "RealtimePacket",
            data,
            ("schema_version", "packet_index", "timestamp_s", "input", "frame", "status"),
        )
        rolling = _optional_mapping("RealtimePacket", data, "rolling")
        sibilants = _optional_mapping("RealtimePacket", data, "sibilants")
        quality = _optional_mapping("RealtimePacket", data, "quality")
        resonance = _optional_mapping("RealtimePacket", data, "resonance")
        exercise = _optional_mapping("RealtimePacket", data, "exercise")
        return cls(
            schema_version=_require_string("RealtimePacket", data, "schema_version"),
            packet_index=_require_int("RealtimePacket", data, "packet_index"),
            timestamp_s=_require_number("RealtimePacket", data, "timestamp_s"),
            input=RealtimeInputMetrics.from_dict(_require_mapping("RealtimePacket", data, "input")),
            frame=RealtimeFrameMetrics.from_dict(_require_mapping("RealtimePacket", data, "frame")),
            rolling=(RealtimeRollingMetrics.from_dict(rolling) if rolling is not None else None),
            sibilants=(
                RealtimeSibilantEstimate.from_dict(sibilants) if sibilants is not None else None
            ),
            quality=(RealtimeQualityEstimate.from_dict(quality) if quality is not None else None),
            resonance=(
                RealtimeResonanceEstimate.from_dict(resonance) if resonance is not None else None
            ),
            exercise=(ExerciseFrameScore.from_dict(exercise) if exercise is not None else None),
            status=RealtimeStatus.from_dict(_require_mapping("RealtimePacket", data, "status")),
        )


def _validate_duration(name: str, value: float, minimum: float, maximum: float) -> float:
    """Bound memory and work: UI uses 2 s rolling windows and 20 ms packets.

    Allow 0.1-30 s windows and 10-1000 ms packets for other clients while
    bounding buffers to 30 s and analysis dispatch to at most 100 Hz.
    """
    value = _validate_finite(name, value)
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}")
    return value
