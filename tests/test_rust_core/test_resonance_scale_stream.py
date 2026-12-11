"""Streaming and WebAssembly parity tests for live resonance_scale."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import parselmouth
import pytest
import vocal_analyzer_core

from tests.test_rust_core.replay import REPO
from tests.test_rust_core.test_wasm_bit_identity import Session, _native, _run, _run_sessions
from vocal_analyzer.engine import resonance_scale as py_rs
from vocal_analyzer.engine.pitch import extract_pitch_frame_track
from vocal_analyzer.realtime.models import RealtimeConfig, RealtimePacket

SAMPLE_WAV = REPO / "web/app/sample/sample.wav"

pytestmark = pytest.mark.xdist_group("rust-core-wasm")


def test_streaming_analyzer_below_16khz_reports_unavailable() -> None:
    cfg = RealtimeConfig(
        sample_rate_hz=8_000,
        enabled_metrics=("levels", "pitch", "resonance_scale"),
    )
    rust = vocal_analyzer_core.StreamingAnalyzer(json.dumps(cfg.to_dict()), clock=lambda: 0.0)
    chunk = np.zeros(160, dtype=np.float32)
    raw = json.loads(rust.accept_samples(chunk, sample_rate_hz=8_000, timestamp_s=0.0))
    assert len(raw) == 1
    packet = RealtimePacket.from_dict(raw[0])
    assert packet.resonance_scale is not None
    assert packet.resonance_scale.confidence == "unavailable"
    assert packet.resonance_scale.reasons == ("sample_rate_below_16khz",)
    assert packet.resonance_scale.scale is None


def test_streaming_analyzer_single_tone_withholds_for_low_variety() -> None:
    rate = 16_000
    cfg = RealtimeConfig(
        sample_rate_hz=rate,
        enabled_metrics=("levels", "pitch", "resonance_scale"),
    )
    rust = vocal_analyzer_core.StreamingAnalyzer(json.dumps(cfg.to_dict()), clock=lambda: 0.0)
    t = np.arange(int(rate * 2.5)) / rate
    sig = sum(np.sin(2.0 * np.pi * 160.0 * k * t) / k for k in range(1, 25))
    sig = (sig / np.max(np.abs(sig)) * 0.3).astype(np.float32)
    hop = 320
    last_packet: RealtimePacket | None = None
    for i in range(0, len(sig), hop):
        chunk = sig[i : i + hop]
        for item in json.loads(
            rust.accept_samples(chunk, sample_rate_hz=rate, timestamp_s=i / rate)
        ):
            last_packet = RealtimePacket.from_dict(item)
    assert last_packet is not None and last_packet.resonance_scale is not None
    rs_est = last_packet.resonance_scale
    assert rs_est.confidence == "unavailable"
    assert rs_est.reasons == ("too_little_sound_variety",)
    assert rs_est.template_variety is not None and rs_est.template_variety < 6.5


def test_streaming_analyzer_connected_speech_matches_saved_and_resets() -> None:
    sound = parselmouth.Sound(str(SAMPLE_WAV))
    rate = round(sound.sampling_frequency)
    samples = np.asarray(sound.values, dtype=np.float32).mean(axis=0)
    saved = py_rs.measure_resonance_scale(sound, extract_pitch_frame_track(sound))
    assert not isinstance(saved, str)

    cfg = RealtimeConfig(
        sample_rate_hz=rate,
        enabled_metrics=("levels", "pitch", "resonance_scale"),
    )
    rust = vocal_analyzer_core.StreamingAnalyzer(json.dumps(cfg.to_dict()), clock=lambda: 0.0)
    hop = round(rate * 0.020)
    valid_scales: list[float] = []
    last_valid = None
    for i in range(0, len(samples) - hop + 1, hop):
        chunk = samples[i : i + hop]
        for item in json.loads(
            rust.accept_samples(chunk, sample_rate_hz=rate, timestamp_s=i / rate)
        ):
            pkt = RealtimePacket.from_dict(item)
            assert pkt.resonance_scale is not None
            if pkt.resonance_scale.scale is not None:
                valid_scales.append(pkt.resonance_scale.scale)
                last_valid = pkt.resonance_scale

    assert valid_scales, "expected streaming resonance_scale readings on sample.wav"
    assert last_valid is not None
    assert last_valid.confidence in ("moderate", "high")
    assert last_valid.uncertainty_pct is not None and last_valid.uncertainty_pct >= 0.0
    assert abs(float(np.median(valid_scales[-50:])) - saved.scale) / saved.scale < 0.05

    silence = np.zeros(hop, dtype=np.float32)
    base_t = len(samples) / rate
    last_pkt = None
    for j in range(510):
        for item in json.loads(
            rust.accept_samples(silence, sample_rate_hz=rate, timestamp_s=base_t + j * 0.020)
        ):
            last_pkt = RealtimePacket.from_dict(item)
    assert last_pkt is not None and last_pkt.resonance_scale is not None
    assert last_pkt.resonance_scale.confidence == "unavailable"
    assert last_pkt.resonance_scale.reasons == ("warming_up",)


def test_streaming_resonance_scale_is_bit_identical_in_wasm_and_frees_cleanly(
    tmp_path: Path,
) -> None:
    sound = parselmouth.Sound(str(SAMPLE_WAV))
    rate = round(sound.sampling_frequency)
    samples = np.asarray(sound.values, dtype=np.float32).mean(axis=0)[: rate * 4]
    hop = round(rate * 0.020)
    cfg = RealtimeConfig(
        sample_rate_hz=rate,
        enabled_metrics=("levels", "pitch", "resonance_scale"),
    )
    cfg_json = json.dumps(cfg.to_dict())
    frames = [
        (
            samples[i : i + hop].astype("<f4").tobytes(),
            json.dumps({"timestamp_s": i / rate}),
        )
        for i in range(0, len(samples) - hop + 1, hop)
    ]
    session = Session("sample-resonance-scale", cfg_json, frames)
    [wasm_out] = _run_sessions(tmp_path, [session])
    assert wasm_out == _native(session)

    report = _run("cycles", tmp_path, cfg_json)
    none = {"allocations": 0, "allocated_bytes": 0}
    for key in ("before", "after_1", "after_100"):
        assert {name: report[key][name] for name in none} == none, key


def test_streaming_resonance_scale_handles_128_sample_chunks_and_pitch_disabled() -> None:
    sound = parselmouth.Sound(str(SAMPLE_WAV))
    rate = round(sound.sampling_frequency)
    samples = np.asarray(sound.values, dtype=np.float32).mean(axis=0)[: rate * 4]
    cfg_pitch = RealtimeConfig(
        sample_rate_hz=rate,
        enabled_metrics=("levels", "pitch", "resonance_scale"),
    )
    cfg_no_pitch = RealtimeConfig(
        sample_rate_hz=rate,
        enabled_metrics=("levels", "resonance_scale"),
    )
    a_hop = vocal_analyzer_core.StreamingAnalyzer(
        json.dumps(cfg_pitch.to_dict()), clock=lambda: 0.0
    )
    a_128 = vocal_analyzer_core.StreamingAnalyzer(
        json.dumps(cfg_pitch.to_dict()), clock=lambda: 0.0
    )
    a_nopitch = vocal_analyzer_core.StreamingAnalyzer(
        json.dumps(cfg_no_pitch.to_dict()), clock=lambda: 0.0
    )

    hop = round(rate * 0.020)
    scales_hop: list[float] = []
    scales_nopitch: list[float] = []
    for i in range(0, len(samples) - hop + 1, hop):
        chunk = samples[i : i + hop]
        for item in json.loads(
            a_hop.accept_samples(chunk, sample_rate_hz=rate, timestamp_s=i / rate)
        ):
            if item["resonance_scale"]["scale"] is not None:
                scales_hop.append(item["resonance_scale"]["scale"])
        for item in json.loads(
            a_nopitch.accept_samples(chunk, sample_rate_hz=rate, timestamp_s=i / rate)
        ):
            assert item["frame"]["f0_hz"] is None
            if item["resonance_scale"]["scale"] is not None:
                scales_nopitch.append(item["resonance_scale"]["scale"])

    scales_128: list[float] = []
    for i in range(0, len(samples) - 128 + 1, 128):
        chunk = samples[i : i + 128]
        for item in json.loads(
            a_128.accept_samples(chunk, sample_rate_hz=rate, timestamp_s=i / rate)
        ):
            if item["resonance_scale"]["scale"] is not None:
                scales_128.append(item["resonance_scale"]["scale"])

    assert scales_hop and scales_128 and scales_nopitch
    assert scales_nopitch == scales_hop
    assert abs(scales_128[-1] - scales_hop[-1]) < 0.01
