"""Behavior of the browser parity release gate (spikes/praat_browser/compare.py)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from spikes.praat_browser import compare

VERSIONS = {"python": "3.13.2", "numpy": "2.2.5", "parselmouth": "0.4.7", "praat": "6.1.38"}


HARNESS = {
    "commit": "a" * 40,
    "uncommitted_changes": False,
    "runtime_id": "runtime-1",
    "runtime_manifest_sha256": "b" * 64,
    "application_sha256": "c" * 64,
    "application_source_revision": "a" * 40,
}


def report() -> dict:
    return {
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


def suite(architecture: str) -> dict:
    rejected = {"status": "rejected", "error": {"code": "INVALID_AUDIO", "message": "silent"}}
    return {
        "harness": dict(HARNESS),
        "environment": VERSIONS | {"architecture": architecture, "system": "Linux"},
        "results": {
            "speech.wav": {
                "status": "complete",
                "audio": {"sample_rate": 16000, "samples": 16000, "sha256": "0" * 64},
                "settings": {},
                "elapsed_seconds": 1.0,
                "report": report(),
            },
            "silence.wav": rejected,
        },
    }


def suites(native_architecture: str = "x86_64") -> tuple[dict, dict]:
    browser = {
        "result": suite("wasm32"),
        "runtime": {"id": "runtime-1"},
        "browser": {"engine": "chromium", "version": "153.0", "architecture": "x64"},
    }
    return suite(native_architecture), browser


def browser_report(browser: dict) -> dict:
    return browser["result"]["results"]["speech.wav"]["report"]


def test_decode_drift_fails_even_when_reports_match() -> None:
    native, browser = suites()
    browser["result"]["results"]["speech.wav"]["audio"]["sha256"] = "1" * 64
    gate = compare.compare(native, browser, "x86_64")["gate"]
    assert gate["failures"] == ["speech.wav: decoded audio differs"]


def test_matching_reports_pass_and_record_the_evidence_identity() -> None:
    native, browser = suites()

    gate = compare.compare(native, browser, "x86_64")["gate"]

    assert gate["passed"] is True
    assert gate["failures"] == []
    assert gate["commit"] == HARNESS["commit"]
    assert gate["runtime"] == {
        "id": "runtime-1",
        "manifest_sha256": HARNESS["runtime_manifest_sha256"],
        "application_sha256": HARNESS["application_sha256"],
    }
    assert gate["native_oracle"] == VERSIONS | {"architecture": "x86_64", "system": "Linux"}
    assert gate["reference_architecture"] == "x86_64"
    assert gate["browser"] == {"engine": "chromium", "version": "153.0", "architecture": "x64"}


def test_runtime_built_from_another_commit_fails() -> None:
    native, browser = suites()
    for run in (native, browser["result"]):
        run["harness"]["application_source_revision"] = "d" * 40

    gate = compare.compare(native, browser, "x86_64")["gate"]

    assert gate["failures"] == [
        f"Runtime application was built from {'d' * 40}, not the harness commit {'a' * 40}"
    ]


def test_uncommitted_changes_fail() -> None:
    native, browser = suites()
    for run in (native, browser["result"]):
        run["harness"]["uncommitted_changes"] = True

    gate = compare.compare(native, browser, "x86_64")["gate"]

    assert gate["failures"] == [f"The harness ran with uncommitted changes to {'a' * 40}"]


def test_browser_loading_another_runtime_fails() -> None:
    native, browser = suites()
    browser["runtime"]["id"] = "runtime-2"

    gate = compare.compare(native, browser, "x86_64")["gate"]

    assert gate["failures"] == [
        "Browser loaded runtime runtime-2, not the prepared runtime runtime-1"
    ]


def test_runs_from_different_prepared_sites_fail() -> None:
    native, browser = suites()
    browser["result"]["harness"]["runtime_manifest_sha256"] = "e" * 64

    gate = compare.compare(native, browser, "x86_64")["gate"]

    assert gate["failures"] == ["Native and browser runs used different prepared sites"]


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


@pytest.mark.parametrize(
    ("track", "frame", "column", "value"),
    [
        ("pitch_contour", 0, 1, 200.001),
        ("formant_tracks", 0, 2, 1500.01),
        ("intensity_contour", 0, 1, 60.0001),
        ("waveform_samples", 1, None, -0.11),
    ],
)
def test_finite_track_value_past_tolerance_fails(
    track: str, frame: int, column: int | None, value: float
) -> None:
    native, browser = suites()
    timeline = browser_report(browser)["timeline"]
    if column is None:
        timeline[track][frame] = value
    else:
        timeline[track][frame][column] = value

    gate = compare.compare(native, browser, "x86_64")["gate"]

    assert gate["failures"] == [f"speech.wav: {track} values exceed tolerance"]


def test_frame_timestamp_shift_fails() -> None:
    native, browser = suites()
    browser_report(browser)["timeline"]["intensity_contour"][0][0] = 0.0100001

    result = compare.compare(native, browser, "x86_64")

    assert result["gate"]["failures"] == ["speech.wav: intensity_contour timestamps differ"]
    tracks = result["fixtures"]["speech.wav"]["tracks"]
    assert tracks["intensity_contour"]["max_timestamp_delta_seconds"] == pytest.approx(1e-7)


def test_track_deltas_within_tolerance_pass_and_are_recorded() -> None:
    native, browser = suites()
    timeline = browser_report(browser)["timeline"]
    timeline["formant_tracks"][0][1] = 500.0000001
    timeline["pitch_contour"][1][0] = 0.0200000000005

    result = compare.compare(native, browser, "x86_64")

    assert result["gate"]["passed"] is True
    tracks = result["fixtures"]["speech.wav"]["tracks"]
    assert tracks["formant_tracks"]["max_measurement_delta"] == pytest.approx(1e-7)
    assert tracks["pitch_contour"]["max_timestamp_delta_seconds"] == pytest.approx(5e-13, rel=1e-3)


def test_track_frame_count_mismatch_fails_without_raising() -> None:
    native, browser = suites()
    browser_report(browser)["timeline"]["intensity_contour"].append([0.02, 61.0])

    gate = compare.compare(native, browser, "x86_64")["gate"]

    assert gate["failures"] == ["speech.wav: intensity_contour frame counts differ"]


def test_changed_rejection_fails() -> None:
    native, browser = suites()
    browser["result"]["results"]["silence.wav"]["error"] = {
        "code": "INVALID_AUDIO",
        "message": "different message",
    }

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
    browser["result"]["environment"]["numpy"] = "2.3.0"

    gate = compare.compare(native, browser, "x86_64")["gate"]

    assert gate["failures"] == ["native/browser numpy versions differ"]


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


def stamp(report: dict, runtime: dict) -> None:
    report["provenance"] = {
        "method_versions": {"center_of_gravity_hz": "4", "formants.vtl_cm": "2"},
        "analysis_settings": {"formant_mode": "whole"},
        "input_sha256": "d" * 64,
        "stored_sha256": None,
        "runtime": runtime,
        "profile": {
            "key": "feminine_reference",
            "target_bands": {},
            "target_directions": {},
            "overrides": {},
        },
    }


def stamped_suites() -> tuple[dict, dict]:
    native, browser = suites()
    stamp(
        native["results"]["speech.wav"]["report"],
        {
            "kind": "installed",
            "package_version": "0.2.0",
            "revision": "a" * 40,
            "revision_source": "build",
        },
    )
    stamp(
        browser_report(browser),
        {
            "kind": "browser",
            "runtime_id": "runtime-1",
            "runtime_manifest_sha256": "b" * 64,
            "application_sha256": "c" * 64,
        },
    )
    return native, browser


def test_provenance_blocks_that_differ_only_in_runtime_pass() -> None:
    native, browser = stamped_suites()

    gate = compare.compare(native, browser, "x86_64")["gate"]

    assert gate["passed"] is True


def test_method_versions_are_read_from_the_provenance_block() -> None:
    native, browser = stamped_suites()
    browser_report(browser)["provenance"]["method_versions"]["formants.vtl_cm"] = "1"

    gate = compare.compare(native, browser, "x86_64")["gate"]

    assert gate["failures"] == [
        "speech.wav: method_versions_equal failed",
        "speech.wav: provenance_equal failed",
    ]


def test_settings_are_read_from_the_provenance_block() -> None:
    native, browser = stamped_suites()
    browser_report(browser)["provenance"]["analysis_settings"]["formant_mode"] = "both"

    gate = compare.compare(native, browser, "x86_64")["gate"]

    assert gate["failures"] == [
        "speech.wav: settings_equal failed",
        "speech.wav: provenance_equal failed",
    ]


def test_input_hash_mismatch_fails_the_provenance_comparison() -> None:
    native, browser = stamped_suites()
    browser_report(browser)["provenance"]["input_sha256"] = "e" * 64

    gate = compare.compare(native, browser, "x86_64")["gate"]

    assert gate["failures"] == ["speech.wav: provenance_equal failed"]


def test_report_missing_the_block_on_one_side_fails() -> None:
    native, browser = stamped_suites()
    del browser_report(browser)["provenance"]

    gate = compare.compare(native, browser, "x86_64")["gate"]

    assert gate["passed"] is False
    assert "speech.wav: provenance_equal failed" in gate["failures"]
