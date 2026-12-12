"""Practice recap measurements come from the same packets on both hosts."""

import json
from pathlib import Path

import pytest

from tests.test_rust_core.replay import replay_streams
from tests.test_rust_core.test_wasm_bit_identity import (
    Session,
    _native,
    _run_sessions,
    _stream_session,
)


@pytest.mark.xdist_group("rust-core-wasm")
def test_practice_recap_packet_parity(tmp_path: Path) -> None:
    speech = next(s for s in replay_streams() if s.name == "cmu-slt-a0001-48000-20ms")
    stream = _stream_session(speech, 1)
    config = json.loads(stream.config)
    config["enabled_metrics"] = [
        "levels",
        "pitch",
        "rolling_pitch",
        "sibilants",
        "resonance",
        "resonance_scale",
    ]
    trial = Session("practice", json.dumps(config), stream.frames)
    native = _native(trial)
    assert _run_sessions(tmp_path, [trial]) == [native]
    packets = [packet for frame in native["frames"] for packet in json.loads(frame["ok"])]
    assert any(
        packet["sibilants"]["center_of_gravity_hz"] and packet["sibilants"]["total_duration_s"]
        for packet in packets
    )
    assert any(
        packet["rolling"]["p95_f0_hz"] > packet["rolling"]["p5_f0_hz"] > 0
        and packet["rolling"]["iqr_f0_hz"] > 0
        for packet in packets
        if packet["rolling"]["p5_f0_hz"]
    )
