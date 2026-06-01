"""Tests for realtime DTO validation and serialization."""

import json

import pytest

from vocal_analyzer.realtime.models import (
    REALTIME_CONFIG_SCHEMA,
    REALTIME_PACKET_SCHEMA,
    REALTIME_REASON_CODES,
    REALTIME_SUMMARY_SCHEMA,
    RealtimeConfig,
    RealtimeFrameMetrics,
    RealtimeInputMetrics,
    RealtimePacket,
    RealtimeQualityEstimate,
    RealtimeResonanceEstimate,
    RealtimeRollingMetrics,
    RealtimeSessionSummary,
    RealtimeSibilantEstimate,
    RealtimeStatus,
)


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
            window_duration_s=0.080,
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
        enabled_metrics=("levels", "pitch", "resonance"),
        rolling_window_s=1.5,
        packet_duration_s=0.020,
    )

    data = config.to_dict()
    assert data["schema_version"] == REALTIME_CONFIG_SCHEMA
    assert json.loads(json.dumps(data)) == data
    assert RealtimeConfig.from_dict(data) == config


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"sample_rate_hz": 1}, "sample_rate_hz"),
        ({"sample_rate_hz": 384_000}, "sample_rate_hz"),
        ({"channel_count": 0}, "channel_count"),
        ({"pitch_floor_hz": 500.0, "pitch_ceiling_hz": 100.0}, "pitch_floor_hz"),
        ({"packet_duration_s": -0.020}, "packet_duration_s"),
        ({"packet_duration_s": 3.0, "rolling_window_s": 1.0}, "packet_duration_s"),
        ({"enabled_metrics": ("levels", "telepathy")}, "enabled_metrics"),
    ],
)
def test_config_rejects_impossible_values(kwargs: dict, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        RealtimeConfig(**kwargs)


def test_packet_round_trip_and_json_serializes() -> None:
    packet = _make_packet()

    data = packet.to_dict()
    assert data["schema_version"] == REALTIME_PACKET_SCHEMA
    assert json.loads(json.dumps(data)) == data
    assert RealtimePacket.from_dict(data) == packet


def test_packet_rejects_negative_timestamp() -> None:
    packet = _make_packet()
    with pytest.raises(ValueError, match="timestamp_s"):
        RealtimePacket(
            packet_index=packet.packet_index,
            timestamp_s=-0.001,
            input=packet.input,
            frame=packet.frame,
        )


def test_packet_rejects_invalid_packet_index() -> None:
    packet = _make_packet()
    with pytest.raises(ValueError, match="packet_index"):
        RealtimePacket(
            packet_index=-1,
            timestamp_s=packet.timestamp_s,
            input=packet.input,
            frame=packet.frame,
        )


def test_metrics_reject_unsupported_confidence_label() -> None:
    with pytest.raises(ValueError, match="confidence must be one of"):
        RealtimeFrameMetrics(
            timestamp_s=0.0,
            duration_s=0.020,
            voiced=False,
            confidence="certain",  # type: ignore[arg-type]
        )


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


def test_session_summary_round_trip() -> None:
    summary = RealtimeSessionSummary(
        duration_s=2.4,
        sample_rate_hz=16_000,
        packet_count=120,
        dropped_packets=2,
        dropped_samples=640,
        clipped_frame_count=1,
        finalized_job_id="job-123",
    )

    data = summary.to_dict()
    assert data["schema_version"] == REALTIME_SUMMARY_SCHEMA
    assert json.loads(json.dumps(data)) == data
    assert RealtimeSessionSummary.from_dict(data) == summary


def test_input_metrics_reject_invalid_probability() -> None:
    with pytest.raises(ValueError, match="clipping_fraction"):
        RealtimeInputMetrics(
            sample_count=320,
            duration_s=0.020,
            rms=0.1,
            peak=0.9,
            clipping_fraction=1.5,
        )
