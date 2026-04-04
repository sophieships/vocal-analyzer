"""Tests for the transcribe CLI command."""

from unittest.mock import MagicMock, patch

from typer.testing import CliRunner

from vocal_analyzer.cli.app import app
from vocal_analyzer.engine.transcription import WhisperNotAvailableError
from vocal_analyzer.models.results import PitchResult

runner = CliRunner()


def test_transcribe_whisper_not_installed(tmp_path):
    """When whisper is not installed, the command should exit with error."""
    audio = tmp_path / "test.wav"
    audio.touch()

    with patch(
        "vocal_analyzer.engine.transcription.transcribe_audio",
        side_effect=WhisperNotAvailableError("not installed"),
    ):
        result = runner.invoke(app, ["transcribe", str(audio)])

    assert result.exit_code == 1
    assert "not installed" in result.output


def test_transcribe_json_output(tmp_path):
    """JSON output should contain transcript data."""
    audio = tmp_path / "test.wav"
    audio.touch()

    from vocal_analyzer.models.transcription import TranscriptResult, TranscriptSegment

    mock_transcript = TranscriptResult(
        full_text="hello",
        segments=[TranscriptSegment(text="hello", start=0.0, end=0.5)],
        model_name="base",
        vowel_formants=[],
    )

    mock_sound = MagicMock()

    with (
        patch(
            "vocal_analyzer.engine.transcription.transcribe_audio",
            return_value=mock_transcript,
        ),
        patch(
            "vocal_analyzer.engine.audio.load_audio",
            return_value=mock_sound,
        ),
        patch(
            "vocal_analyzer.cli.transcribe_cmd.extract_pitch",
            return_value=(
                PitchResult(
                    mean=180.0,
                    median=178.0,
                    min=160.0,
                    max=200.0,
                    std_dev=10.0,
                    range=40.0,
                    percentage_voiced=1.0,
                    std_dev_semitones=1.2,
                ),
                MagicMock(),
            ),
        ),
        patch(
            "vocal_analyzer.engine.vowel_formants.extract_segment_formants",
            return_value=[],
        ),
    ):
        result = runner.invoke(app, ["transcribe", str(audio), "--format", "json"])

    assert result.exit_code == 0
    assert "hello" in result.output
    assert "base" in result.output


def test_transcribe_invalid_model(tmp_path):
    """Unsupported model names should be caught."""
    audio = tmp_path / "test.wav"
    audio.touch()

    with patch(
        "vocal_analyzer.engine.transcription.transcribe_audio",
        side_effect=ValueError("Unsupported model"),
    ):
        result = runner.invoke(app, ["transcribe", str(audio), "--model", "huge"])

    # The ValueError propagates — typer shows an error
    assert result.exit_code != 0
