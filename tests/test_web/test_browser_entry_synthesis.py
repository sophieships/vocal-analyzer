"""Sketch rendering through the browser worker's Python entry point."""

from __future__ import annotations

import base64
import importlib.util
import json
import sys
import wave
from io import BytesIO
from pathlib import Path

import pytest

REPORT = Path(__file__).parents[1] / "fixtures/web/speech_report.json"
CONFIG = {"goal_profile": "feminine_reference"}
OVERRIDES = {
    "target_overrides": {
        "pitch": {"low": 160.0, "high": 250.0},
        "resonance": {"low": 1100.0, "high": 1300.0},
    }
}


def load_entry():
    spec = importlib.util.spec_from_file_location(
        "browser_entry", "web/browser-runtime/browser_entry.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def synthesize(request: dict) -> dict:
    return json.loads(load_entry().synthesize_json(json.dumps(request)))


def seconds(payload: dict) -> float:
    with wave.open(BytesIO(base64.b64decode(payload["wav_base64"]))) as wav:
        return wav.getnframes() / wav.getframerate()


def test_target_sketch_uses_the_overridden_band_midpoints() -> None:
    pytest.importorskip("klattwerk")
    payload = synthesize(
        {
            "sketch": {"kind": "target", "duration_s": 0.8},
            "config": CONFIG,
            "preferences": OVERRIDES,
        }
    )

    assert payload["params"]["f0_hz"] == 200.0
    assert payload["params"]["formants_hz"] == [600.0, 1800.0, 3000.0, 4200.0, 5400.0]
    assert payload["params"]["tilt_db"] == 0.0
    assert abs(seconds(payload) - 0.8) < 0.05


def test_take_sketch_reads_the_saved_report_sent_by_the_worker() -> None:
    pytest.importorskip("klattwerk")
    report = json.loads(REPORT.read_text())
    stored = report["analysis"]

    payload = synthesize(
        {
            "sketch": {"kind": "take"},
            "report": report,
            "config": CONFIG,
            "preferences": {},
        }
    )

    assert payload["params"]["f0_hz"] == stored["pitch"]["median"]
    assert payload["params"]["formants_hz"][:3] == [
        stored["formants"]["whole_recording"][f"f{i}_median"] for i in (1, 2, 3)
    ]
    assert abs(seconds(payload) - 1.5) < 0.05


@pytest.mark.parametrize("report", [None, {"metrics": []}, {"analysis": {"pitch": "broken"}}])
def test_take_without_a_usable_analysis_is_sketch_unavailable(report) -> None:
    payload = synthesize(
        {"sketch": {"kind": "take"}, "report": report, "config": CONFIG, "preferences": {}}
    )

    assert payload["error"]["code"] == "sketch_unavailable"


def test_missing_klattwerk_is_capability_unavailable(monkeypatch) -> None:
    monkeypatch.setitem(sys.modules, "klattwerk", None)
    payload = synthesize(
        {"sketch": {"kind": "target"}, "config": CONFIG, "preferences": OVERRIDES}
    )

    assert payload["error"]["code"] == "CAPABILITY_UNAVAILABLE"
    assert "klattwerk is unavailable" in payload["error"]["message"]
