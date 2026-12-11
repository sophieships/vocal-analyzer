"""Input validation at the analyze command boundary."""

import pytest
from typer.testing import CliRunner

from vocal_analyzer.cli.app import app


@pytest.mark.parametrize("ceiling", ["nan", "inf"])
def test_analyze_command_rejects_nonfinite_max_formant(ceiling, tmp_path, monkeypatch):
    audio_file = tmp_path / "test.wav"
    audio_file.write_bytes(b"RIFF")

    def should_not_analyze(*_args, **_kwargs):
        pytest.fail("Analysis ran with a nonfinite formant ceiling")

    monkeypatch.setattr("vocal_analyzer.native_inference.analyze_file", should_not_analyze)

    result = CliRunner().invoke(app, ["analyze", str(audio_file), "--max-formant", ceiling])

    assert result.exit_code == 1
    assert f"max_formant must be positive and finite, got {ceiling}" in result.output
