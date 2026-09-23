"""Behaviour of the browser parity release gate (spikes/praat_browser/compare.py)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from spikes.praat_browser import compare

VERSIONS = {"python": "3.13.2", "numpy": "2.2.5", "parselmouth": "0.4.7", "praat": "6.1.38"}


def report(architecture: str = "x86_64") -> dict:
    return {
        "provenance": VERSIONS | {"architecture": architecture, "elapsed_seconds": 1.0},
        "analysis": {
            "pitch": {"median": 200.0},
            "formants": {"f1_median": 500.0},
            "measurement_warnings": [],
        },
        "metrics": {"pitch": {"display": "200 Hz"}},
        "metric_evidence": {"pitch": {"frames": 10}},
        "summary": {"text": "Pitch 200 Hz"},
        "analysis_settings": {"formant_mode": "whole"},
        "method_versions": {"pitch": 1},
        "timeline": {
            "pitch_contour": [[0.01, 200.0], [0.02, None]],
            "formant_tracks": [[0.01, 500.0, 1500.0]],
            "intensity_contour": [[0.01, 60.0]],
            "waveform_samples": [0.1, -0.1],
        },
    }


def suites(native_architecture: str = "x86_64") -> tuple[dict, dict]:
    rejected = {"status": "rejected", "error": "silent", "error_type": "UnusableAudioError"}
    native = {
        "speech.wav": {"status": "complete", "config": {}, "report": report(native_architecture)},
        "silence.wav": rejected,
    }
    browser_report = report("wasm32")
    browser = {
        "result": {
            "speech.wav": {"status": "complete", "config": {}, "report": browser_report},
            "silence.wav": dict(rejected),
        },
        "browser": {"engine": "chromium", "version": "153.0"},
    }
    return native, browser


def browser_report(browser: dict) -> dict:
    return browser["result"]["speech.wav"]["report"]


def test_matching_reports_pass_and_record_the_native_oracle() -> None:
    native, browser = suites()

    gate = compare.compare(native, browser, "x86_64")["gate"]

    assert gate["passed"] is True
    assert gate["failures"] == []
    assert gate["native_oracle"] == VERSIONS | {"architecture": "x86_64"}
    assert gate["reference_architecture"] == "x86_64"
    assert gate["browser"] == {"engine": "chromium", "version": "153.0"}


def test_display_mismatch_fails_even_when_numbers_are_within_tolerance() -> None:
    native, browser = suites()
    browser_report(browser)["metrics"]["pitch"]["display"] = "201 Hz"

    gate = compare.compare(native, browser, "x86_64")["gate"]

    assert gate["passed"] is False
    assert gate["failures"] == ["speech.wav: metric_displays_equal failed"]


def test_aggregate_delta_within_existing_tolerance_passes() -> None:
    native, browser = suites()
    browser_report(browser)["analysis"]["pitch"]["median"] = 200.5

    result = compare.compare(native, browser, "x86_64")

    assert result["gate"]["passed"] is True
    assert result["fixtures"]["speech.wav"]["metrics"]["pitch.median"]["absolute_delta"] == 0.5


def test_aggregate_missingness_mismatch_fails() -> None:
    native, browser = suites()
    browser_report(browser)["analysis"]["formants"]["f1_median"] = None

    gate = compare.compare(native, browser, "x86_64")["gate"]

    assert gate["failures"] == ["speech.wav: formants.f1_median missingness differs"]


def test_track_missingness_mismatch_fails() -> None:
    native, browser = suites()
    browser_report(browser)["timeline"]["formant_tracks"][0][2] = None

    gate = compare.compare(native, browser, "x86_64")["gate"]

    assert gate["failures"] == ["speech.wav: formant_tracks missingness differs"]


def test_track_frame_count_mismatch_fails_without_raising() -> None:
    native, browser = suites()
    browser_report(browser)["timeline"]["intensity_contour"].append([0.02, 61.0])

    gate = compare.compare(native, browser, "x86_64")["gate"]

    assert gate["failures"] == ["speech.wav: intensity_contour frame counts differ"]


def test_changed_rejection_fails() -> None:
    native, browser = suites()
    browser["result"]["silence.wav"]["error"] = "different message"

    gate = compare.compare(native, browser, "x86_64")["gate"]

    assert gate["failures"] == ["silence.wav: expected rejection differs"]


def test_native_oracle_on_another_architecture_fails() -> None:
    native, browser = suites(native_architecture="arm64")

    gate = compare.compare(native, browser, "x86_64")["gate"]

    assert gate["passed"] is False
    assert gate["native_oracle"]["architecture"] == "arm64"
    assert gate["failures"] == [
        "Native oracle architecture arm64 is not the declared reference architecture x86_64"
    ]


def test_native_version_mismatch_fails() -> None:
    native, browser = suites()
    browser_report(browser)["provenance"]["numpy"] = "2.3.0"

    gate = compare.compare(native, browser, "x86_64")["gate"]

    assert gate["failures"] == ["speech.wav: native/browser numpy versions differ"]


@pytest.mark.parametrize(("native_architecture", "exit_code"), [("x86_64", 0), ("arm64", 1)])
def test_command_writes_the_gate_and_exits_with_its_result(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    native_architecture: str,
    exit_code: int,
) -> None:
    native, browser = suites(native_architecture)
    native_path, browser_path = tmp_path / "native.json", tmp_path / "browser.json"
    native_path.write_text(json.dumps(native))
    browser_path.write_text(json.dumps(browser))

    status = compare.main(["compare.py", str(native_path), str(browser_path)])

    gate = json.loads(capsys.readouterr().out)["gate"]
    assert status == exit_code
    assert gate["passed"] is (exit_code == 0)
