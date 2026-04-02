from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from vocal_analyzer.cli import analyze_cmd
from vocal_analyzer.cli.app import app
from vocal_analyzer.engine.audio import UnusableAudioError

runner = CliRunner()


def test_analyze_command_handles_unusable_audio_cleanly(monkeypatch) -> None:
    def raise_unusable(_path: Path, config=None):
        raise UnusableAudioError("Recording contains no voiced audio and cannot be analyzed.")

    monkeypatch.setattr(analyze_cmd, "analyze_file", raise_unusable)

    result = runner.invoke(app, ["analyze", "bad.wav"])

    assert result.exit_code == 1
    assert "Recording contains no voiced audio and cannot be analyzed." in result.output
    assert "Traceback" not in result.output
