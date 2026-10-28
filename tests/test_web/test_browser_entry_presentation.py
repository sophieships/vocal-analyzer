"""The browser worker presents a saved report under the current goal profile (ADR 0010)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
RUNTIME = {
    "kind": "browser",
    "runtime_id": "pyodide-0.29.5-test",
    "runtime_manifest_sha256": "b" * 64,
    "application_sha256": "c" * 64,
}
NO_OVERRIDES: dict = {"target_overrides": {}}
PITCH_OVERRIDE_150_170 = {"target_overrides": {"pitch": {"low": 150, "high": 170}}}
FEMININE_SNAPSHOT = {
    "key": "feminine_reference",
    "overrides": {},
    "target_bands": {
        "expressiveness": {"high": 6.0, "low": 3.0},
        "pitch": {"high": 255, "low": 165},
        "resonance": {"high": 1300, "low": 1175},
    },
    "target_directions": {"expressiveness": "center", "pitch": "up", "resonance": "up"},
}


def _config(goal_profile: str) -> dict:
    return {"goal_profile": goal_profile, "whisper_model": "base", "whisper_backend": "auto"}


@pytest.fixture
def browser_entry():
    spec = importlib.util.spec_from_file_location(
        "browser_entry", REPO_ROOT / "web" / "browser-runtime" / "browser_entry.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def feminine_report(browser_entry, tmp_path, sine_200hz) -> dict:
    """A report analysed under the feminine profile, as the browser store saves it."""
    audio = tmp_path / "take.wav"
    sine_200hz.scale_peak(0.5)
    sine_200hz.save(str(audio), "WAV")
    request = {
        "path": str(audio),
        "settings": {},
        "config": _config("feminine_reference"),
        "preferences": NO_OVERRIDES,
        "provenance": {
            "input_sha256": "a" * 64,
            "stored_sha256": None,
            "rerun_of": None,
            "runtime": RUNTIME,
        },
    }
    response = browser_entry.analyze_json(json.dumps(request), lambda _: None, lambda: False)
    return json.loads(response)["report"]


def _present(browser_entry, report: dict, goal_profile: str, preferences: dict) -> dict:
    request = {"report": report, "config": _config(goal_profile), "preferences": preferences}
    return json.loads(browser_entry.present_json(json.dumps(request)))["report"]


def _f0_state(report: dict) -> str:
    return next(m for m in report["metrics"] if m["key"] == "f0")["extras"]["target_state"]


def test_a_saved_report_presents_the_current_profile_and_bands(browser_entry, feminine_report):
    report = _present(
        browser_entry, feminine_report, "androgynous_reference", PITCH_OVERRIDE_150_170
    )

    # The 200 Hz sine is inside the feminine pitch band (165-255 Hz) it was
    # analysed under and above the current 150-170 Hz override.
    assert _f0_state(feminine_report) == "in"
    assert report["targets"] == {
        "pitch": {"low": 150.0, "high": 170.0},
        "resonance": {"low": 1100.0, "high": 1175.0},
        "expressiveness": {"low": 3.0, "high": 6.0},
    }
    assert report["target_directions"] == {
        "pitch": "center", "resonance": "center", "expressiveness": "center",
    }
    assert _f0_state(report) == "above"
    assert report["presented_profile"] == {
        "key": "androgynous_reference",
        "display_name": "Androgynous reference",
    }


def test_the_report_keeps_its_analysis_time_profile_snapshot(browser_entry, feminine_report):
    report = _present(
        browser_entry, feminine_report, "androgynous_reference", PITCH_OVERRIDE_150_170
    )

    assert report["provenance"]["profile"] == FEMININE_SNAPSHOT


def test_a_report_without_a_block_presents_the_current_profile(browser_entry, feminine_report):
    stored = {key: value for key, value in feminine_report.items() if key != "provenance"}

    report = _present(browser_entry, stored, "androgynous_reference", NO_OVERRIDES)

    assert report["targets"]["pitch"] == {"low": 145.0, "high": 175.0}
    assert report["presented_profile"]["key"] == "androgynous_reference"
