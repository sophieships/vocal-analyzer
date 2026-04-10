from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from vocal_analyzer.cli import analyze_cmd
from vocal_analyzer.cli.app import app
from vocal_analyzer.engine.audio import UnusableAudioError

runner = CliRunner()


def test_analyze_command_passes_no_preprocess_flag(monkeypatch) -> None:
    captured_config = {}

    def capture_config(_path: Path, config=None):
        captured_config["preprocess"] = config.preprocess
        raise UnusableAudioError("stop early")

    monkeypatch.setattr(analyze_cmd, "analyze_file", capture_config)

    runner.invoke(app, ["analyze", "test.wav", "--no-preprocess"])
    assert captured_config["preprocess"] is False

    runner.invoke(app, ["analyze", "test.wav"])
    assert captured_config["preprocess"] is True


def test_analyze_command_handles_unusable_audio_cleanly(monkeypatch) -> None:
    def raise_unusable(_path: Path, config=None):
        raise UnusableAudioError("Recording contains no voiced audio and cannot be analyzed.")

    monkeypatch.setattr(analyze_cmd, "analyze_file", raise_unusable)

    result = runner.invoke(app, ["analyze", "bad.wav"])

    assert result.exit_code == 1
    assert "Recording contains no voiced audio and cannot be analyzed." in result.output
    assert "Traceback" not in result.output
