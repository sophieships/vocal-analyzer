"""The browser worker presents a saved report under the current goal profile (ADR 0010)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from tests.helpers.web_api import _seed_job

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
def feminine_report(browser_entry, sine_200hz) -> dict:
    """A report analyzed under the feminine profile, as the browser store saves it."""
    sine_200hz.scale_peak(0.5)
    request = {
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
    response = browser_entry.analyze_json(
        json.dumps(request),
        sine_200hz.values[0],
        sine_200hz.sampling_frequency,
        lambda _: None,
        lambda: False,
    )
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
    # analyzed under and above the current 150-170 Hz override.
    assert _f0_state(feminine_report) == "in"
    assert report["targets"] == {
        "pitch": {"low": 150.0, "high": 170.0},
        "resonance": {"low": 1100.0, "high": 1175.0},
        "expressiveness": {"low": 3.0, "high": 6.0},
    }
    assert report["target_directions"] == {
        "pitch": "center",
        "resonance": "center",
        "expressiveness": "center",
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


# Four rows 0.2 s apart, three usable: values 1000, 1200 and 1100 Hz, support 0.6 s.
PRE_P4_TRACKS = [
    [0.0, 500.0, 1500.0, 2500.0],
    [0.2, 400.0, 2000.0, 2800.0],
    [0.4, None, None, None],
    [0.6, 300.0, 1500.0, 2500.0],
]
PRESENTED_RESONANCE = {
    "row_estimator": "timeline_burg_f1_f3_v1",
    "series": [[0.0, 1000.0], [0.2, 1200.0], [0.4, None], [0.6, 1100.0]],
    "summary": {
        "estimator": "timeline_burg_f1_f3_median_v1",
        "value_hz": 1100.0,
        "support_s": 0.6,
        "unavailable_reason": None,
    },
}


def _pre_p4(report: dict, tracks: object) -> dict:
    """The report as a release before the F1-F3 summary stored it."""
    stored = {key: value for key, value in report.items() if key != "resonance_f1_f3"}
    return {**stored, "timeline": {**report["timeline"], "formant_tracks": tracks}}


def test_an_old_report_gains_the_f1_f3_summary_on_read(browser_entry, feminine_report):
    stored = _pre_p4(feminine_report, PRE_P4_TRACKS)
    formants = {**stored["analysis"]["formants"], "formant_dispersion_hz": 1187.5}
    stored = {**stored, "analysis": {**stored["analysis"], "formants": formants}}

    report = _present(browser_entry, stored, "feminine_reference", NO_OVERRIDES)

    assert report["resonance_f1_f3"] == PRESENTED_RESONANCE
    assert report["analysis"]["formants"]["formant_dispersion_hz"] == 1187.5


def test_a_report_with_malformed_tracks_reads_unavailable(browser_entry, feminine_report):
    stored = _pre_p4(feminine_report, [[0.0, 500.0, 1500.0]])

    report = _present(browser_entry, stored, "feminine_reference", NO_OVERRIDES)

    assert report["resonance_f1_f3"]["series"] == []
    assert report["resonance_f1_f3"]["summary"]["unavailable_reason"] == "malformed_tracks"


def test_both_adapters_present_the_same_f1_f3_summary(browser_entry, feminine_report, client):
    """The installed server's session read and the browser worker give one stored report the
    same field."""
    stored = _pre_p4(feminine_report, PRE_P4_TRACKS)
    _seed_job("pre-p4", status="done", result=stored)

    installed = client.get("/api/v1/sessions/pre-p4").json()["result"]
    browser = _present(browser_entry, stored, "feminine_reference", NO_OVERRIDES)

    assert installed["resonance_f1_f3"] == PRESENTED_RESONANCE
    assert browser["resonance_f1_f3"] == installed["resonance_f1_f3"]
    assert (
        installed["analysis"]["formants"]["formant_dispersion_hz"]
        == (stored["analysis"]["formants"]["formant_dispersion_hz"])
    )


def test_restored_aligned_reading_compares_in_worker_without_inference(
    browser_entry, feminine_report
):
    goal = "feminine_reference"
    reading = {"goal_profile": goal, "vowels": {"AE1": [500, 1500, 2500]}}
    history = [
        {"id": str(day), "timestamp": f"2026-01-0{day}T00:00:00Z", "reading": reading}
        for day in [3, 2, 1]
    ]
    request = {
        "report": {
            **feminine_report,
            "reading_vowels": {**reading, "vowels": {"AE1": [550, 1650, 2750]}},
        },
        "config": {**_config(goal), "goal_set_at": 1},
        "preferences": NO_OVERRIDES,
        "readingContext": {"id": "4", "timestamp": "2026-01-04T00:00:00Z", "history": history},
    }
    report = json.loads(browser_entry.present_json(json.dumps(request)))["report"]
    assert report["vowel_baseline"]["shift_percent"] == pytest.approx(10)
    assert report["analysis"] == feminine_report["analysis"]
