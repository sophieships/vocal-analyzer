"""The analyze command stamps the ADR 0004 provenance block on its report."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from tests.helpers.cli_analyze import _redirect_store
from vocal_analyzer.cli import analyze_cmd
from vocal_analyzer.cli.app import app
from vocal_analyzer.config import UserConfig
from vocal_analyzer.web.preferences import Preferences, TargetOverride, save_preferences

runner = CliRunner()

FIXTURES = Path(__file__).resolve().parents[2] / "spikes" / "fixtures"
WAV_SHA256 = "7862eb2cccb56875910f6bf46f9b8d26dac36e7672829aabe3956b0837ae122e"
MP3_SHA256 = "5d325fe53bbcbd53d1357ecb39227046174ad372d66206c8f885ad257722888e"


@pytest.fixture(autouse=True)
def _own_config_dir(tmp_path, monkeypatch) -> None:
    """Saved preferences stay with the test that saved them."""
    monkeypatch.setenv("VOCAL_ANALYZER_CONFIG_DIR", str(tmp_path / "config"))


def _printed_report(output: str) -> dict:
    """The JSON report printed first; a save message may follow it."""
    report, _ = json.JSONDecoder().raw_decode(output.lstrip())
    return report


def test_json_output_and_saved_session_carry_the_same_block(tmp_path, monkeypatch) -> None:
    store = _redirect_store(tmp_path, monkeypatch)
    monkeypatch.setattr(
        analyze_cmd,
        "settle_unchosen_goal_profile",
        lambda _sessions: UserConfig(goal_profile="feminine_reference", goal_profile_chosen=True),
    )

    result = runner.invoke(
        app, ["analyze", str(FIXTURES / "cmu-slt-a0001.wav"), "--format", "json"]
    )

    assert result.exit_code == 0, result.output
    report = _printed_report(result.output)
    block = report["provenance"]
    assert set(block) == {
        "method_versions",
        "analysis_settings",
        "input_sha256",
        "stored_sha256",
        "runtime",
        "profile",
    }
    assert block["input_sha256"] == WAV_SHA256
    assert block["stored_sha256"] is None
    assert block["runtime"]["kind"] == "installed"
    assert block["profile"]["key"] == "feminine_reference"
    assert block["profile"]["overrides"] == {}
    assert block["analysis_settings"]["goal_profile"] == "feminine_reference"
    assert block["analysis_settings"]["sibilant_method"] == "energy"
    assert report["analysis"]["pitch"]["median"] > 0

    jobs, _ = store.list(kind="analyze", status="done", label_set=True, limit=10)
    assert len(jobs) == 1
    assert jobs[0].result == report


def test_block_records_the_saved_band_overrides(monkeypatch) -> None:
    monkeypatch.setattr(
        analyze_cmd,
        "settle_unchosen_goal_profile",
        lambda _sessions: UserConfig(goal_profile="feminine_reference", goal_profile_chosen=True),
    )
    save_preferences(Preferences(target_overrides={"pitch": TargetOverride(low=150.0, high=190.0)}))

    result = runner.invoke(
        app,
        ["analyze", str(FIXTURES / "cmu-slt-a0001.wav"), "--format", "json", "--no-save"],
    )

    assert result.exit_code == 0, result.output
    profile = _printed_report(result.output)["provenance"]["profile"]
    assert profile["overrides"] == {"pitch": {"low": 150.0, "high": 190.0}}
    assert profile["target_bands"]["pitch"] == {"low": 150.0, "high": 190.0}


def test_input_hash_is_of_the_file_as_given_before_decoding() -> None:
    result = runner.invoke(
        app,
        ["analyze", str(FIXTURES / "cmu-slt-a0001-mono.mp3"), "--format", "json", "--no-save"],
    )

    assert result.exit_code == 0, result.output
    block = _printed_report(result.output)["provenance"]
    assert block["input_sha256"] == MP3_SHA256
    assert block["stored_sha256"] is None


def test_hidden_classification_changes_the_report_not_the_stamp(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(
        analyze_cmd,
        "settle_unchosen_goal_profile",
        lambda _sessions: UserConfig(goal_profile="feminine_reference", goal_profile_chosen=True),
    )
    store = _redirect_store(tmp_path, monkeypatch)
    monkeypatch.setattr(
        analyze_cmd,
        "settle_unchosen_goal_profile",
        lambda _sessions: UserConfig(
            goal_profile="feminine_reference", goal_profile_chosen=True, show_classification=False
        ),
    )
    out_path = tmp_path / "report.md"

    result = runner.invoke(
        app,
        [
            "analyze",
            str(FIXTURES / "cmu-slt-a0001.wav"),
            "--format",
            "md",
            "--output",
            str(out_path),
        ],
    )

    assert result.exit_code == 0, result.output
    assert "Classification" not in out_path.read_text(encoding="utf-8")
    jobs, _ = store.list(kind="analyze", status="done", label_set=True, limit=10)
    assert jobs[0].result["provenance"]["profile"] == {
        "key": "feminine_reference",
        "target_bands": {
            "pitch": {"low": 165, "high": 255},
            "resonance": {"low": 1175, "high": 1300},
            "expressiveness": {"low": 3.0, "high": 6.0},
        },
        "target_directions": {"pitch": "up", "resonance": "up", "expressiveness": "center"},
        "overrides": {},
    }


def test_provenance_flag_prints_the_stored_block_after_the_table(tmp_path, monkeypatch) -> None:
    store = _redirect_store(tmp_path, monkeypatch)

    result = runner.invoke(app, ["analyze", str(FIXTURES / "cmu-slt-a0001.wav"), "--provenance"])

    assert result.exit_code == 0, result.output
    table_end = result.output.index("\n{")
    assert "Voice Analysis Results" in result.output[:table_end]
    printed = _printed_report(result.output[table_end:])
    jobs, _ = store.list(kind="analyze", status="done", label_set=True, limit=10)
    assert printed == jobs[0].result["provenance"]
    assert printed["input_sha256"] == WAV_SHA256


def test_provenance_flag_with_json_output_prints_one_report() -> None:
    result = runner.invoke(
        app,
        [
            "analyze",
            str(FIXTURES / "cmu-slt-a0001.wav"),
            "--format",
            "json",
            "--provenance",
            "--no-save",
        ],
    )

    assert result.exit_code == 0, result.output
    report, end = json.JSONDecoder().raw_decode(result.output.lstrip())
    assert report["provenance"]["input_sha256"] == WAV_SHA256
    assert result.output.lstrip()[end:].strip() == ""


@pytest.mark.parametrize("command", ["analyze", "transcribe"])
@pytest.mark.parametrize("ceiling", ["999", "16001", "nan", "inf", "-inf", "0", "-1"])
def test_invalid_formant_ceiling_is_a_usage_error(command: str, ceiling: str) -> None:
    result = runner.invoke(app, [command, "input.wav", "--max-formant", ceiling])
    assert result.exit_code == 2
    assert "1000 to 16000 Hz" in result.output


@pytest.mark.parametrize("command", ["analyze", "transcribe"])
@pytest.mark.parametrize("ceiling", ["true", "false"])
def test_boolean_formant_ceiling_is_a_usage_error(command: str, ceiling: str) -> None:
    result = runner.invoke(app, [command, "input.wav", "--max-formant", ceiling])
    assert result.exit_code == 2
    assert "Invalid value for" in result.output


def test_block_records_a_fixed_formant_ceiling_and_no_preprocessing() -> None:
    result = runner.invoke(
        app,
        [
            "analyze",
            str(FIXTURES / "cmu-slt-a0001.wav"),
            "--format",
            "json",
            "--no-save",
            "--max-formant",
            "5000",
            "--no-preprocess",
        ],
    )

    assert result.exit_code == 0, result.output
    settings = _printed_report(result.output)["provenance"]["analysis_settings"]
    assert settings["max_formant_hz"] == 5000.0
    assert settings["preprocess"] is False


def test_block_records_the_default_ceiling_choice_and_preprocessing() -> None:
    result = runner.invoke(
        app, ["analyze", str(FIXTURES / "cmu-slt-a0001.wav"), "--format", "json", "--no-save"]
    )

    assert result.exit_code == 0, result.output
    settings = _printed_report(result.output)["provenance"]["analysis_settings"]
    assert settings["max_formant_hz"] is None
    assert settings["preprocess"] is True
