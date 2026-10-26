"""The browser worker presents a saved report against its analysis profile (ADR 0007, point 4)."""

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
PITCH_OVERRIDE_220_280 = {"target_overrides": {"pitch": {"low": 220, "high": 280}}}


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


def _present(browser_entry, report: dict, goal_profile: str, preferences: dict, **basis) -> dict:
    request = {
        "report": report,
        "config": _config(goal_profile),
        "preferences": preferences,
        **basis,
    }
    return json.loads(browser_entry.present_json(json.dumps(request)))["report"]


def test_a_saved_report_keeps_the_profile_it_was_analysed_with(browser_entry, feminine_report):
    report = _present(browser_entry, feminine_report, "androgynous_reference", NO_OVERRIDES)

    assert report["targets"] == {
        "pitch": {"low": 165.0, "high": 255.0},
        "resonance": {"low": 1175.0, "high": 1300.0},
        "expressiveness": {"low": 3.0, "high": 6.0},
    }
    assert report["presented_profile"] == {
        "key": "feminine_reference",
        "display_name": "Feminine reference",
        "basis": "analysis",
        "matches_current": False,
        "current_key": "androgynous_reference",
        "current_display_name": "Androgynous reference",
    }


def test_the_current_basis_re_presents_against_the_current_profile(browser_entry, feminine_report):
    report = _present(
        browser_entry, feminine_report, "androgynous_reference", NO_OVERRIDES, basis="current"
    )

    assert report["targets"]["pitch"] == {"low": 145.0, "high": 175.0}
    assert report["targets"]["resonance"] == {"low": 1100.0, "high": 1175.0}
    assert report["presented_profile"] == {
        "key": "androgynous_reference",
        "display_name": "Androgynous reference",
        "basis": "current",
        "matches_current": True,
        "current_key": "androgynous_reference",
        "current_display_name": "Androgynous reference",
    }


def test_a_profile_snapshot_keeps_its_analysis_time_bands(browser_entry, feminine_report):
    snapshot = feminine_report["provenance"]["profile"]
    bands = {**snapshot["target_bands"], "pitch": {"low": 180.0, "high": 240.0}}
    provenance = {**feminine_report["provenance"], "profile": {**snapshot, "target_bands": bands}}
    stored = {**feminine_report, "provenance": provenance}

    report = _present(browser_entry, stored, "feminine_reference", PITCH_OVERRIDE_220_280)
    current = _present(
        browser_entry, stored, "feminine_reference", PITCH_OVERRIDE_220_280, basis="current"
    )

    assert report["targets"]["pitch"] == {"low": 180.0, "high": 240.0}
    assert report["presented_profile"]["matches_current"] is False
    assert current["targets"]["pitch"] == {"low": 220.0, "high": 280.0}


def test_a_report_without_a_block_takes_its_analysed_profile_with_current_overrides(
    browser_entry, feminine_report
):
    stored = {key: value for key, value in feminine_report.items() if key != "provenance"}

    report = _present(browser_entry, stored, "androgynous_reference", PITCH_OVERRIDE_220_280)

    assert report["targets"]["pitch"] == {"low": 220.0, "high": 280.0}
    assert report["targets"]["resonance"] == {"low": 1175.0, "high": 1300.0}
    assert report["presented_profile"]["key"] == "feminine_reference"
    assert report["presented_profile"]["matches_current"] is False


def test_another_goal_with_an_override_leaves_the_stored_bands_until_re_presented(
    browser_entry, feminine_report
):
    preferences = {"target_overrides": {"pitch": {"low": 150, "high": 170}}}

    stored = _present(browser_entry, feminine_report, "androgynous_reference", preferences)
    current = _present(
        browser_entry, feminine_report, "androgynous_reference", preferences, basis="current"
    )

    assert stored["targets"]["pitch"] == {"low": 165.0, "high": 255.0}
    assert stored["targets"]["resonance"] == {"low": 1175.0, "high": 1300.0}
    assert current["targets"]["pitch"] == {"low": 150.0, "high": 170.0}
    assert current["targets"]["resonance"] == {"low": 1100.0, "high": 1175.0}
