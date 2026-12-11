"""Shared constants and wire validators for transient realtime DTOs."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from math import isfinite
from typing import Any, Final, Literal, TypeAlias

from vocal_analyzer.realtime import wire_keys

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
    "sample_rate_below_16khz",
    "scale_out_of_range",
    "too_little_sound_variety",
    "competing_scale_minimum",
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
    "sample_rate_below_16khz",
    "scale_out_of_range",
    "too_little_sound_variety",
    "competing_scale_minimum",
)

RealtimeMetricName: TypeAlias = Literal[
    "levels",
    "pitch",
    "rolling_pitch",
    "sibilants",
    "quality",
    "resonance",
    "resonance_scale",
]
VALID_REALTIME_METRICS: Final[tuple[RealtimeMetricName, ...]] = (
    "levels",
    "pitch",
    "rolling_pitch",
    "sibilants",
    "quality",
    "resonance",
    "resonance_scale",
)


def validate_finite(name: str, value: Any) -> float:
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


def validate_non_negative(name: str, value: float) -> float:
    value = validate_finite(name, value)
    if value < 0:
        raise ValueError(f"{name} must be non-negative")
    return value


def validate_positive(name: str, value: float) -> float:
    value = validate_finite(name, value)
    if value <= 0:
        raise ValueError(f"{name} must be positive")
    return value


def validate_probability(name: str, value: float) -> float:
    value = validate_finite(name, value)
    if not 0.0 <= value <= 1.0:
        raise ValueError(f"{name} must be between 0.0 and 1.0")
    return value


def validate_strict_int(name: str, value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer")
    return value


def validate_bool(name: str, value: Any) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{name} must be a boolean")
    return value


def validate_confidence(value: str) -> RealtimeConfidenceLabel:
    if value not in VALID_REALTIME_CONFIDENCE_LABELS:
        raise ValueError(
            "confidence must be one of "
            + ", ".join(repr(label) for label in VALID_REALTIME_CONFIDENCE_LABELS)
        )
    return value


def coerce_reasons(reasons: Iterable[str]) -> tuple[RealtimeReasonCode, ...]:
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


def coerce_enabled_metrics(metrics: Iterable[str]) -> tuple[RealtimeMetricName, ...]:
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


def require_string(dto_name: str, data: Mapping[str, Any], key: str) -> str:
    wire_keys.require_wire_key(dto_name, data, key)
    value = data[key]
    if not isinstance(value, str):
        raise ValueError(f"{dto_name} field {key!r} must be a string")
    return value


def require_int(dto_name: str, data: Mapping[str, Any], key: str) -> int:
    wire_keys.require_wire_key(dto_name, data, key)
    return validate_strict_int(f"{dto_name} field {key!r}", data[key])


def optional_int(dto_name: str, data: Mapping[str, Any], key: str, default: int) -> int:
    if key not in data:
        return default
    return require_int(dto_name, data, key)


def require_bool(dto_name: str, data: Mapping[str, Any], key: str) -> bool:
    wire_keys.require_wire_key(dto_name, data, key)
    return validate_bool(f"{dto_name} field {key!r}", data[key])


def optional_bool(dto_name: str, data: Mapping[str, Any], key: str, default: bool) -> bool:
    if key not in data:
        return default
    return require_bool(dto_name, data, key)


def require_number(dto_name: str, data: Mapping[str, Any], key: str) -> float:
    wire_keys.require_wire_key(dto_name, data, key)
    try:
        return validate_finite(key, data[key])
    except ValueError as exc:
        raise ValueError(f"{dto_name} field {key!r}: {exc}") from exc


def optional_number(dto_name: str, data: Mapping[str, Any], key: str, default: float) -> float:
    if key not in data:
        return default
    return require_number(dto_name, data, key)


def require_mapping(dto_name: str, data: Mapping[str, Any], key: str) -> Mapping[str, Any]:
    wire_keys.require_wire_key(dto_name, data, key)
    value = data[key]
    if not isinstance(value, Mapping):
        raise ValueError(f"{dto_name} field {key!r} must be an object")
    return value


def optional_mapping(dto_name: str, data: Mapping[str, Any], key: str) -> Mapping[str, Any] | None:
    value = data.get(key)
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise ValueError(f"{dto_name} field {key!r} must be an object or null")
    return value


def optional_string_sequence(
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


def optional_float(name: str, value: Any) -> float | None:
    if value is None:
        return None
    return validate_finite(name, value)


def optional_non_negative(name: str, value: Any) -> float | None:
    if value is None:
        return None
    return validate_non_negative(name, value)


def require_nested(name: str, value: Any, expected: type) -> None:
    if not isinstance(value, expected):
        raise ValueError(f"{name} must be a {expected.__name__}")


def optional_nested(name: str, value: Any, expected: type) -> None:
    if value is not None and not isinstance(value, expected):
        raise ValueError(f"{name} must be a {expected.__name__} or None")
