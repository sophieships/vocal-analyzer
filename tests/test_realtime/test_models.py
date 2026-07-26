"""Tests for realtime DTO validation and serialization."""

import json
from typing import get_args

import pytest

import vocal_analyzer.realtime as realtime
from vocal_analyzer.exercises.library import build_exercise_library
from vocal_analyzer.exercises.scoring import score_exercise_frame
from vocal_analyzer.exercises.targets import ExerciseTargetProfile
from vocal_analyzer.realtime.models import (
    REALTIME_CONFIG_SCHEMA,
    REALTIME_PACKET_SCHEMA,
    REALTIME_REASON_CODES,
    RealtimeConfidenceLabel,
    RealtimeConfig,
    RealtimeFrameMetrics,
    RealtimeInputMetrics,
    RealtimeMetricName,
    RealtimePacket,
    RealtimeQualityEstimate,
    RealtimeReasonCode,
    RealtimeResonanceEstimate,
    RealtimeRollingMetrics,
    RealtimeSibilantEstimate,
    RealtimeStatus,
)


def _exercise():
    profile = ExerciseTargetProfile(
        pitch_anchor_hz=180.0,
        pitch_low_hz=150.0,
        pitch_high_hz=220.0,
        resonance_anchor_hz=1120.0,
        history_count=2,
    )
    library = {exercise.id: exercise for exercise in build_exercise_library(profile)}
    return library["constant-pitch"]


def _resonance_exercise():
    profile = ExerciseTargetProfile(
        pitch_anchor_hz=180.0,
        pitch_low_hz=150.0,
        pitch_high_hz=220.0,
        resonance_anchor_hz=1120.0,
        history_count=2,
    )
    library = {exercise.id: exercise for exercise in build_exercise_library(profile)}
    return library["resonance-target"]


def _make_packet() -> RealtimePacket:
    return RealtimePacket(
        packet_index=3,
        timestamp_s=0.060,
        input=RealtimeInputMetrics(
            sample_count=320,
            duration_s=0.020,
            rms=0.12,
            peak=0.48,
            clipping_fraction=0.0,
        ),
        frame=RealtimeFrameMetrics(
            timestamp_s=0.060,
            duration_s=0.020,
            voiced=True,
            confidence="low",
            reasons=("live_preview",),
            f0_hz=180.0,
            rms_dbfs=-18.2,
            peak_dbfs=-6.4,
        ),
        rolling=RealtimeRollingMetrics(
            window_duration_s=2.0,
            confidence="moderate",
            reasons=("trailing_window",),
            median_f0_hz=180.0,
            p5_f0_hz=160.0,
            p25_f0_hz=172.0,
            p75_f0_hz=190.0,
            p95_f0_hz=205.0,
            iqr_f0_hz=18.0,
            std_dev_semitones=1.2,
            pitch_dynamism_quotient=0.05,
            percentage_voiced=0.88,
        ),
        sibilants=RealtimeSibilantEstimate(
            confidence="low",
            reasons=("trailing_window",),
            center_of_gravity_hz=7200.0,
            spread_hz=900.0,
            skewness=0.1,
            kurtosis=2.4,
            segment_count=1,
            total_duration_s=0.08,
        ),
        quality=RealtimeQualityEstimate(
            confidence="low",
            reasons=("live_preview",),
            periodicity=0.71,
            brightness=0.33,
            spectral_slope_db_per_octave=-4.2,
        ),
        resonance=RealtimeResonanceEstimate(
            confidence="low",
            reasons=("experimental", "trailing_window"),
            f1_median_hz=520.0,
            f2_median_hz=1700.0,
            f3_median_hz=2800.0,
            formant_dispersion_hz=1100.0,
        ),
        status=RealtimeStatus(analysis_latency_ms=2.4, queue_depth=1),
    )


def test_config_round_trip_and_json_serializes() -> None:
    config = RealtimeConfig(
        sample_rate_hz=48_000,
        channel_count=2,
        min_level_dbfs=-60.0,
        enabled_metrics=("levels", "pitch", "resonance"),
        rolling_window_s=1.5,
        packet_duration_s=0.020,
    )

    data = config.to_dict()
    assert data["schema_version"] == REALTIME_CONFIG_SCHEMA
    assert json.loads(json.dumps(data)) == data
    assert RealtimeConfig.from_dict(data) == config


def test_config_exercise_round_trip_and_json_serializes() -> None:
    config = RealtimeConfig(exercise=_exercise())

    data = config.to_dict()

    assert data["exercise"]["id"] == "constant-pitch"
    assert json.loads(json.dumps(data)) == data
    assert RealtimeConfig.from_dict(data) == config


def test_config_resonance_exercise_requires_resonance_metric_enabled() -> None:
    with pytest.raises(ValueError, match="resonance exercises"):
        RealtimeConfig(
            enabled_metrics=("levels", "pitch"),
            exercise=_resonance_exercise(),
        )

    config = RealtimeConfig(
        enabled_metrics=("levels", "pitch", "resonance"),
        exercise=_resonance_exercise(),
    )
    assert config.exercise == _resonance_exercise()


def test_schema_literals_are_stable_wire_contracts() -> None:
    assert REALTIME_CONFIG_SCHEMA == "realtime-config-v1"
    assert REALTIME_PACKET_SCHEMA == "realtime-packet-v2"


def test_package_reexports_literal_aliases() -> None:
    assert hasattr(realtime, "RealtimeConfidenceLabel")
    assert hasattr(realtime, "RealtimeReasonCode")
    assert hasattr(realtime, "RealtimeMetricName")


def test_config_wire_key_set_is_stable() -> None:
    data = RealtimeConfig().to_dict()

    assert set(data) == {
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
    }


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"sample_rate_hz": 1}, "sample_rate_hz"),
        ({"sample_rate_hz": 384_000}, "sample_rate_hz"),
        ({"channel_count": 0}, "channel_count"),
        ({"pitch_floor_hz": 500.0, "pitch_ceiling_hz": 100.0}, "pitch_floor_hz"),
        ({"min_level_dbfs": -130.0}, "min_level_dbfs"),
        ({"min_level_dbfs": 1.0}, "min_level_dbfs"),
        ({"packet_duration_s": -0.020}, "packet_duration_s"),
        ({"packet_duration_s": 3.0, "rolling_window_s": 1.0}, "packet_duration_s"),
        ({"enabled_metrics": ("levels", "telepathy")}, "enabled_metrics"),
    ],
)
def test_config_rejects_impossible_values(kwargs: dict, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        RealtimeConfig(**kwargs)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"sample_rate_hz": True},
        {"channel_count": False},
    ],
)
def test_config_constructor_rejects_bool_int_fields(kwargs: dict) -> None:
    with pytest.raises(ValueError):
        RealtimeConfig(**kwargs)


@pytest.mark.parametrize("enabled_metrics", [None, 42, "levels", (1,)])
def test_config_from_dict_rejects_non_array_enabled_metrics(enabled_metrics) -> None:
    data = RealtimeConfig().to_dict()
    data["enabled_metrics"] = enabled_metrics

    with pytest.raises(ValueError, match="enabled_metrics"):
        RealtimeConfig.from_dict(data)


def test_config_rejects_packet_schema_version() -> None:
    with pytest.raises(ValueError, match="schema_version"):
        RealtimeConfig(schema_version=REALTIME_PACKET_SCHEMA)


def test_config_from_dict_rejects_packet_schema_version() -> None:
    data = RealtimeConfig().to_dict()
    data["schema_version"] = REALTIME_PACKET_SCHEMA

    with pytest.raises(ValueError, match="schema_version"):
        RealtimeConfig.from_dict(data)


def test_config_from_dict_rejects_missing_schema_version() -> None:
    data = RealtimeConfig().to_dict()
    del data["schema_version"]

    with pytest.raises(ValueError, match="schema_version"):
        RealtimeConfig.from_dict(data)


def test_packet_round_trip_and_json_serializes() -> None:
    packet = _make_packet()

    data = packet.to_dict()
    assert data["schema_version"] == REALTIME_PACKET_SCHEMA
    assert json.loads(json.dumps(data)) == data
    assert RealtimePacket.from_dict(data) == packet


def test_packet_exercise_score_round_trip_and_json_serializes() -> None:
    exercise_score = score_exercise_frame(
        _exercise(),
        timestamp_s=0.060,
        voiced=True,
        f0_hz=181.0,
    )
    packet = _make_packet()
    with_exercise = RealtimePacket(
        packet_index=packet.packet_index,
        timestamp_s=packet.timestamp_s,
        input=packet.input,
        frame=packet.frame,
        rolling=packet.rolling,
        sibilants=packet.sibilants,
        quality=packet.quality,
        resonance=packet.resonance,
        exercise=exercise_score,
        status=packet.status,
    )

    data = with_exercise.to_dict()

    assert data["exercise"]["exercise_id"] == "constant-pitch"
    assert json.loads(json.dumps(data)) == data
    assert RealtimePacket.from_dict(data) == with_exercise


def test_packet_wire_key_set_is_stable() -> None:
    data = _make_packet().to_dict()

    assert set(data) == {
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
    }


def test_sub_dto_wire_key_sets_are_stable() -> None:
    packet = _make_packet()

    assert set(packet.input.to_dict()) == {
        "sample_count",
        "duration_s",
        "rms",
        "peak",
        "clipping_fraction",
        "is_silence",
    }
    assert set(packet.frame.to_dict()) == {
        "timestamp_s",
        "duration_s",
        "voiced",
        "confidence",
        "reasons",
        "f0_hz",
        "rms_dbfs",
        "peak_dbfs",
        "clipping_fraction",
    }
    assert packet.rolling is not None
    assert set(packet.rolling.to_dict()) == {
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
    }
    assert packet.sibilants is not None
    assert set(packet.sibilants.to_dict()) == {
        "confidence",
        "reasons",
        "center_of_gravity_hz",
        "spread_hz",
        "skewness",
        "kurtosis",
        "segment_count",
        "total_duration_s",
    }
    assert packet.quality is not None
    assert set(packet.quality.to_dict()) == {
        "confidence",
        "reasons",
        "periodicity",
        "brightness",
        "spectral_slope_db_per_octave",
    }
    assert packet.resonance is not None
    assert set(packet.resonance.to_dict()) == {
        "confidence",
        "reasons",
        "f1_median_hz",
        "f2_median_hz",
        "f3_median_hz",
        "formant_dispersion_hz",
    }
    assert set(packet.status.to_dict()) == {
        "analysis_latency_ms",
        "queue_depth",
        "dropped_packets",
        "dropped_samples",
        "reasons",
    }


def test_packet_rejects_negative_timestamp() -> None:
    packet = _make_packet()
    with pytest.raises(ValueError, match="timestamp_s"):
        RealtimePacket(
            packet_index=packet.packet_index,
            timestamp_s=-0.001,
            input=packet.input,
            frame=packet.frame,
        )


@pytest.mark.parametrize(
    "factory",
    [
        lambda: RealtimeInputMetrics(
            sample_count=True,
            duration_s=0.020,
            rms=0.1,
            peak=0.2,
            clipping_fraction=0.0,
        ),
        lambda: RealtimeInputMetrics(
            sample_count=320,
            duration_s=0.020,
            rms=0.1,
            peak=0.2,
            clipping_fraction=0.0,
            is_silence=0,
        ),
        lambda: RealtimeFrameMetrics(
            timestamp_s=0.0,
            duration_s=0.020,
            voiced=1,
            confidence="low",
        ),
        lambda: RealtimePacket(
            packet_index=True,
            timestamp_s=0.0,
            input=_make_packet().input,
            frame=_make_packet().frame,
        ),
        lambda: RealtimeSibilantEstimate(confidence="low", segment_count=True),
        lambda: RealtimeStatus(queue_depth=True),
        lambda: RealtimeStatus(dropped_packets=True),
        lambda: RealtimeStatus(dropped_samples=True),
    ],
)
def test_constructors_reject_collapsed_bool_int_fields(factory) -> None:
    with pytest.raises(ValueError):
        factory()


def test_packet_rejects_invalid_packet_index() -> None:
    packet = _make_packet()
    with pytest.raises(ValueError, match="packet_index"):
        RealtimePacket(
            packet_index=-1,
            timestamp_s=packet.timestamp_s,
            input=packet.input,
            frame=packet.frame,
        )


def test_packet_rejects_config_schema_version() -> None:
    packet = _make_packet()
    with pytest.raises(ValueError, match="schema_version"):
        RealtimePacket(
            schema_version=REALTIME_CONFIG_SCHEMA,
            packet_index=packet.packet_index,
            timestamp_s=packet.timestamp_s,
            input=packet.input,
            frame=packet.frame,
        )


def test_packet_from_dict_rejects_config_schema_version() -> None:
    data = _make_packet().to_dict()
    data["schema_version"] = REALTIME_CONFIG_SCHEMA

    with pytest.raises(ValueError, match="schema_version"):
        RealtimePacket.from_dict(data)


def test_packet_from_dict_rejects_missing_schema_version() -> None:
    data = _make_packet().to_dict()
    del data["schema_version"]

    with pytest.raises(ValueError, match="schema_version"):
        RealtimePacket.from_dict(data)


def test_packet_from_dict_rejects_missing_status() -> None:
    data = _make_packet().to_dict()
    del data["status"]

    with pytest.raises(ValueError, match="status"):
        RealtimePacket.from_dict(data)


@pytest.mark.parametrize(
    ("loader", "data", "missing_key"),
    [
        (RealtimeInputMetrics.from_dict, _make_packet().input.to_dict(), "sample_count"),
        (RealtimeFrameMetrics.from_dict, _make_packet().frame.to_dict(), "timestamp_s"),
        (RealtimeRollingMetrics.from_dict, _make_packet().rolling.to_dict(), "window_duration_s"),
        (RealtimeSibilantEstimate.from_dict, _make_packet().sibilants.to_dict(), "confidence"),
        (RealtimeQualityEstimate.from_dict, _make_packet().quality.to_dict(), "confidence"),
        (RealtimeResonanceEstimate.from_dict, _make_packet().resonance.to_dict(), "confidence"),
        (RealtimePacket.from_dict, _make_packet().to_dict(), "packet_index"),
    ],
)
def test_from_dict_rejects_missing_required_wire_keys(
    loader,
    data: dict,
    missing_key: str,
) -> None:
    del data[missing_key]

    with pytest.raises(ValueError, match=missing_key):
        loader(data)


@pytest.mark.parametrize(
    "key",
    ["input", "frame", "rolling", "sibilants", "quality", "resonance", "exercise", "status"],
)
def test_packet_from_dict_rejects_non_mapping_nested_payloads(key: str) -> None:
    data = _make_packet().to_dict()
    data[key] = "not-an-object"

    with pytest.raises(ValueError, match=key):
        RealtimePacket.from_dict(data)


@pytest.mark.parametrize(
    ("loader", "data"),
    [
        (RealtimeFrameMetrics.from_dict, _make_packet().frame.to_dict()),
        (RealtimeRollingMetrics.from_dict, _make_packet().rolling.to_dict()),
        (RealtimeSibilantEstimate.from_dict, _make_packet().sibilants.to_dict()),
        (RealtimeQualityEstimate.from_dict, _make_packet().quality.to_dict()),
        (RealtimeResonanceEstimate.from_dict, _make_packet().resonance.to_dict()),
        (RealtimeStatus.from_dict, _make_packet().status.to_dict()),
    ],
)
@pytest.mark.parametrize("reasons", [None, 42, "live_preview", (1,)])
def test_from_dict_rejects_non_array_reasons(loader, data: dict, reasons) -> None:
    data["reasons"] = reasons

    with pytest.raises(ValueError, match="reasons"):
        loader(data)


@pytest.mark.parametrize(
    ("loader", "data", "field", "bad_value"),
    [
        (RealtimeConfig.from_dict, RealtimeConfig().to_dict(), "sample_rate_hz", "16000"),
        (RealtimeConfig.from_dict, RealtimeConfig().to_dict(), "channel_count", True),
        (RealtimeInputMetrics.from_dict, _make_packet().input.to_dict(), "sample_count", True),
        (RealtimeInputMetrics.from_dict, _make_packet().input.to_dict(), "sample_count", 12.5),
        (RealtimeInputMetrics.from_dict, _make_packet().input.to_dict(), "duration_s", "0.02"),
        (RealtimeInputMetrics.from_dict, _make_packet().input.to_dict(), "is_silence", 0),
        (RealtimeFrameMetrics.from_dict, _make_packet().frame.to_dict(), "voiced", 1),
        (RealtimeFrameMetrics.from_dict, _make_packet().frame.to_dict(), "timestamp_s", "0.06"),
        (RealtimeStatus.from_dict, _make_packet().status.to_dict(), "queue_depth", True),
        (RealtimePacket.from_dict, _make_packet().to_dict(), "packet_index", True),
        (RealtimePacket.from_dict, _make_packet().to_dict(), "timestamp_s", "0.06"),
    ],
)
def test_from_dict_rejects_collapsed_json_types(
    loader,
    data: dict,
    field: str,
    bad_value,
) -> None:
    data[field] = bad_value

    with pytest.raises(ValueError, match=field):
        loader(data)


@pytest.mark.parametrize(
    ("loader", "data"),
    [
        (RealtimeConfig.from_dict, RealtimeConfig().to_dict()),
        (RealtimeInputMetrics.from_dict, _make_packet().input.to_dict()),
        (RealtimeFrameMetrics.from_dict, _make_packet().frame.to_dict()),
        (RealtimeRollingMetrics.from_dict, _make_packet().rolling.to_dict()),
        (RealtimeSibilantEstimate.from_dict, _make_packet().sibilants.to_dict()),
        (RealtimeQualityEstimate.from_dict, _make_packet().quality.to_dict()),
        (RealtimeResonanceEstimate.from_dict, _make_packet().resonance.to_dict()),
        (RealtimeStatus.from_dict, _make_packet().status.to_dict()),
        (RealtimePacket.from_dict, _make_packet().to_dict()),
    ],
)
def test_from_dict_rejects_unknown_wire_keys(loader, data: dict) -> None:
    data["future_field"] = "surprise"

    with pytest.raises(ValueError, match="unsupported keys"):
        loader(data)


def test_metrics_reject_unsupported_confidence_label() -> None:
    with pytest.raises(ValueError, match="confidence must be one of"):
        RealtimeFrameMetrics(
            timestamp_s=0.0,
            duration_s=0.020,
            voiced=False,
            confidence="certain",  # type: ignore[arg-type]
        )


def test_rolling_metrics_reject_invalid_percentage_voiced() -> None:
    with pytest.raises(ValueError, match="percentage_voiced"):
        RealtimeRollingMetrics(
            window_duration_s=1.0,
            confidence="low",
            reasons=("trailing_window",),
            percentage_voiced=1.5,
        )


def test_optional_metric_validation_names_the_field() -> None:
    with pytest.raises(ValueError, match="median_f0_hz"):
        RealtimeRollingMetrics(
            window_duration_s=1.0,
            confidence="low",
            median_f0_hz=float("inf"),
        )
    with pytest.raises(ValueError, match="f1_median_hz"):
        RealtimeResonanceEstimate(confidence="low", f1_median_hz=float("inf"))
    with pytest.raises(ValueError, match="f1_median_hz"):
        RealtimeResonanceEstimate.from_dict(
            {
                "confidence": "low",
                "reasons": [],
                "f1_median_hz": "not-a-number",
                "f2_median_hz": None,
                "f3_median_hz": None,
                "formant_dispersion_hz": None,
            }
        )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"analysis_latency_ms": -1.0},
        {"queue_depth": -1},
        {"dropped_packets": -1},
        {"dropped_samples": -1},
        {"reasons": ("not_a_reason",)},
    ],
)
def test_status_rejects_invalid_transport_invariants(kwargs: dict) -> None:
    with pytest.raises(ValueError):
        RealtimeStatus(**kwargs)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"segment_count": -1},
        {"total_duration_s": -0.1},
        {"center_of_gravity_hz": -1.0},
        {"confidence": "certain"},
        {"reasons": ("not_a_reason",)},
    ],
)
def test_sibilant_estimate_rejects_invalid_invariants(kwargs: dict) -> None:
    params = {"confidence": "low"}
    params.update(kwargs)
    with pytest.raises(ValueError):
        RealtimeSibilantEstimate(**params)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"periodicity": 1.1},
        {"periodicity": -0.1},
        {"brightness": -1.0},
        {"spectral_slope_db_per_octave": float("inf")},
        {"confidence": "certain"},
        {"reasons": ("not_a_reason",)},
    ],
)
def test_quality_estimate_rejects_invalid_invariants(kwargs: dict) -> None:
    params = {"confidence": "low"}
    params.update(kwargs)
    with pytest.raises(ValueError):
        RealtimeQualityEstimate(**params)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"f1_median_hz": -1.0},
        {"f2_median_hz": -1.0},
        {"f3_median_hz": -1.0},
        {"formant_dispersion_hz": -1.0},
        {"confidence": "certain"},
        {"reasons": ("not_a_reason",)},
    ],
)
def test_resonance_estimate_rejects_invalid_invariants(kwargs: dict) -> None:
    params = {"confidence": "low"}
    params.update(kwargs)
    with pytest.raises(ValueError):
        RealtimeResonanceEstimate(**params)


def test_metrics_reject_unknown_reason_code() -> None:
    with pytest.raises(ValueError, match="reason codes must be one of"):
        RealtimeRollingMetrics(
            window_duration_s=1.0,
            confidence="unavailable",
            reasons=("unknown",),  # type: ignore[arg-type]
        )


def test_reason_codes_are_stable_analyzer_data() -> None:
    assert REALTIME_REASON_CODES == (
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


def test_literal_type_aliases_match_exported_constant_tuples() -> None:
    assert set(get_args(RealtimeReasonCode)) == set(REALTIME_REASON_CODES)
    assert set(get_args(RealtimeConfidenceLabel)) == {
        "high",
        "moderate",
        "low",
        "unavailable",
    }
    assert set(get_args(RealtimeMetricName)) == {
        "levels",
        "pitch",
        "rolling_pitch",
        "sibilants",
        "quality",
        "resonance",
    }


def test_input_metrics_reject_invalid_probability() -> None:
    with pytest.raises(ValueError, match="clipping_fraction"):
        RealtimeInputMetrics(
            sample_count=320,
            duration_s=0.020,
            rms=0.1,
            peak=0.9,
            clipping_fraction=1.5,
        )


@pytest.mark.parametrize(
    ("field", "bad_value"),
    [
        ("input", {"not": "a dto"}),
        ("frame", "frame"),
        ("status", 7),
    ],
)
def test_packet_rejects_malformed_required_nested_dtos(field: str, bad_value) -> None:
    packet = _make_packet()
    kwargs = {
        "packet_index": packet.packet_index,
        "timestamp_s": packet.timestamp_s,
        "input": packet.input,
        "frame": packet.frame,
        "status": packet.status,
    }
    kwargs[field] = bad_value

    with pytest.raises(ValueError, match=field):
        RealtimePacket(**kwargs)


@pytest.mark.parametrize(
    "field",
    ["rolling", "sibilants", "quality", "resonance", "exercise"],
)
def test_packet_rejects_malformed_optional_nested_dtos(field: str) -> None:
    packet = _make_packet()

    with pytest.raises(ValueError, match=field):
        RealtimePacket(
            packet_index=packet.packet_index,
            timestamp_s=packet.timestamp_s,
            input=packet.input,
            frame=packet.frame,
            **{field: {"not": "a dto"}},
        )


def test_packet_accepts_all_none_optional_subpackets_warm_up_shape() -> None:
    """Warm-up packets carry only input/frame; every optional subpacket is None."""
    packet = RealtimePacket(
        packet_index=0,
        timestamp_s=0.0,
        input=_make_packet().input,
        frame=_make_packet().frame,
    )

    data = packet.to_dict()

    assert data["rolling"] is None
    assert data["sibilants"] is None
    assert data["quality"] is None
    assert data["resonance"] is None
    assert data["exercise"] is None
    assert data["status"] == RealtimeStatus().to_dict()
    assert json.loads(json.dumps(data)) == data
    assert RealtimePacket.from_dict(data) == packet


def test_config_accepts_empty_enabled_metrics() -> None:
    """``enabled_metrics=()`` is valid for transport/recorder-only sessions."""
    config = RealtimeConfig(enabled_metrics=())

    data = config.to_dict()

    assert data["enabled_metrics"] == []
    assert json.loads(json.dumps(data)) == data
    assert RealtimeConfig.from_dict(data) == config


@pytest.mark.parametrize("sample_rate_hz", [8_000, 192_000])
def test_config_accepts_exact_sample_rate_bounds(sample_rate_hz: int) -> None:
    config = RealtimeConfig(sample_rate_hz=sample_rate_hz)

    assert config.sample_rate_hz == sample_rate_hz


@pytest.mark.parametrize("sample_rate_hz", [7_999, 192_001])
def test_config_rejects_sample_rates_just_outside_bounds(sample_rate_hz: int) -> None:
    with pytest.raises(ValueError, match="sample_rate_hz"):
        RealtimeConfig(sample_rate_hz=sample_rate_hz)


def test_config_rejects_equal_pitch_floor_and_ceiling() -> None:
    with pytest.raises(ValueError, match="pitch_floor_hz"):
        RealtimeConfig(pitch_floor_hz=200.0, pitch_ceiling_hz=200.0)


def test_config_accepts_packet_duration_equal_to_rolling_window() -> None:
    config = RealtimeConfig(packet_duration_s=1.5, rolling_window_s=1.5)

    assert config.packet_duration_s == pytest.approx(1.5)
    assert config.rolling_window_s == pytest.approx(1.5)


@pytest.mark.parametrize("window_duration_s", [0.0, -1.0])
def test_rolling_metrics_reject_non_positive_window_duration(
    window_duration_s: float,
) -> None:
    with pytest.raises(ValueError, match="window_duration_s"):
        RealtimeRollingMetrics(
            window_duration_s=window_duration_s,
            confidence="low",
        )
