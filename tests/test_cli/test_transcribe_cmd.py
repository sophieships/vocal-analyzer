"""Tests for the transcribe CLI command."""

import math
from unittest.mock import MagicMock, patch

import numpy as np
import pytest
from typer.testing import CliRunner

from vocal_analyzer.cli.app import app
from vocal_analyzer.cli.config import UserConfig
from vocal_analyzer.engine.formant_analysis import PreparedFormantAnalysis, select_formant_ceiling
from vocal_analyzer.engine.transcription import WhisperNotAvailableError
from vocal_analyzer.models.results import PitchResult
from vocal_analyzer.models.transcription import TranscriptResult, TranscriptSegment

runner = CliRunner()


@pytest.fixture(autouse=True)
def _stub_user_config():
    """Keep transcribe tests off the real user config file."""
    with patch(
        "vocal_analyzer.cli.transcribe_cmd.load_config",
        return_value=UserConfig(),
    ):
        yield


def _stub_pitch_extraction():
    """Build a (PitchResult, voiced_info) pair suitable for patching extract_pitch."""
    voiced_info = MagicMock(voiced_times=np.array([0.1, 0.2, 0.3]))
    pitch_result = PitchResult(
        mean=180.0,
        median=178.0,
        min=160.0,
        max=200.0,
        std_dev=10.0,
        range=40.0,
        percentage_voiced=1.0,
        std_dev_semitones=1.2,
    )
    return pitch_result, voiced_info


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
    # Mirror production: extract_pitch returns a VoicedInfo whose
    # voiced_times is an ndarray, not a list. Using a list here used
    # to silently pass because np.searchsorted accepts list-likes,
    # but it hid the real type contract.
    voiced_info = MagicMock(voiced_times=np.array([0.1, 0.2, 0.3]))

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
                voiced_info,
            ),
        ),
        patch(
            "vocal_analyzer.engine.vowel_formants.extract_segment_formants",
            return_value=[],
        ) as segment_formants_mock,
    ):
        result = runner.invoke(app, ["transcribe", str(audio), "--format", "json"])

    assert result.exit_code == 0
    assert "hello" in result.output
    assert "base" in result.output
    assert np.array_equal(
        segment_formants_mock.call_args.kwargs["voiced_times"],
        np.array([0.1, 0.2, 0.3]),
    )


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


def test_transcribe_uses_configured_default_model(tmp_path):
    """Without --model, transcribe should pick up the value from user config."""
    audio = tmp_path / "test.wav"
    audio.touch()

    mock_transcript = TranscriptResult(
        full_text="hi",
        segments=[TranscriptSegment(text="hi", start=0.0, end=0.2)],
        model_name="small",
        vowel_formants=[],
    )
    pitch_result, voiced_info = _stub_pitch_extraction()

    with (
        patch(
            "vocal_analyzer.cli.transcribe_cmd.load_config",
            return_value=UserConfig(whisper_model="small"),
        ),
        patch(
            "vocal_analyzer.engine.transcription.transcribe_audio",
            return_value=mock_transcript,
        ) as transcribe_mock,
        patch(
            "vocal_analyzer.engine.audio.load_audio",
            return_value=MagicMock(),
        ),
        patch(
            "vocal_analyzer.cli.transcribe_cmd.extract_pitch",
            return_value=(pitch_result, voiced_info),
        ),
        patch(
            "vocal_analyzer.engine.vowel_formants.extract_segment_formants",
            return_value=[],
        ),
    ):
        result = runner.invoke(app, ["transcribe", str(audio), "--format", "json"])

    assert result.exit_code == 0, result.output
    assert transcribe_mock.call_args.kwargs["model_name"] == "small"


def test_transcribe_flag_overrides_configured_model(tmp_path):
    """An explicit --model flag should win over the persisted config value."""
    audio = tmp_path / "test.wav"
    audio.touch()

    mock_transcript = TranscriptResult(
        full_text="hi",
        segments=[TranscriptSegment(text="hi", start=0.0, end=0.2)],
        model_name="tiny",
        vowel_formants=[],
    )
    pitch_result, voiced_info = _stub_pitch_extraction()

    with (
        patch(
            "vocal_analyzer.cli.transcribe_cmd.load_config",
            return_value=UserConfig(whisper_model="small"),
        ),
        patch(
            "vocal_analyzer.engine.transcription.transcribe_audio",
            return_value=mock_transcript,
        ) as transcribe_mock,
        patch(
            "vocal_analyzer.engine.audio.load_audio",
            return_value=MagicMock(),
        ),
        patch(
            "vocal_analyzer.cli.transcribe_cmd.extract_pitch",
            return_value=(pitch_result, voiced_info),
        ),
        patch(
            "vocal_analyzer.engine.vowel_formants.extract_segment_formants",
            return_value=[],
        ),
    ):
        result = runner.invoke(
            app,
            ["transcribe", str(audio), "--model", "tiny", "--format", "json"],
        )

    assert result.exit_code == 0, result.output
    assert transcribe_mock.call_args.kwargs["model_name"] == "tiny"


def test_transcribe_zero_pitch_uses_unknown_ceiling_fallback(tmp_path):
    """Silence-style median=0 should not degrade the automatic ceiling to 5000 Hz."""
    audio = tmp_path / "test.wav"
    audio.touch()

    from vocal_analyzer.models.transcription import TranscriptResult, TranscriptSegment

    mock_transcript = TranscriptResult(
        full_text="hello",
        segments=[TranscriptSegment(text="hello", start=0.0, end=0.5)],
        model_name="base",
        vowel_formants=[],
    )

    class _FakeSound:
        def get_total_duration(self) -> float:
            return 1.0

    class _FakeFormant:
        def get_value_at_time(self, _formant_index: int, _time: float) -> float:
            return math.nan

    def _prepare_with_unknown_fallback(*_args, **kwargs):
        assert kwargs["pitch_median_hz"] == 0.0
        assert kwargs["max_formant"] is None
        assert select_formant_ceiling(kwargs["pitch_median_hz"]) == 5500.0
        return PreparedFormantAnalysis(
            formant=_FakeFormant(),
            formant_ceiling_hz=5500.0,
        )

    with (
        patch(
            "vocal_analyzer.engine.transcription.transcribe_audio",
            return_value=mock_transcript,
        ),
        patch(
            "vocal_analyzer.engine.audio.load_audio",
            return_value=_FakeSound(),
        ),
        patch(
            "vocal_analyzer.cli.transcribe_cmd.extract_pitch",
            return_value=(
                PitchResult(
                    mean=0.0,
                    median=0.0,
                    min=0.0,
                    max=0.0,
                    std_dev=0.0,
                    range=0.0,
                    percentage_voiced=0.0,
                    std_dev_semitones=None,
                ),
                MagicMock(),
            ),
        ),
        patch(
            "vocal_analyzer.engine.vowel_formants.prepare_formant_analysis",
            side_effect=_prepare_with_unknown_fallback,
        ) as prepare_mock,
    ):
        result = runner.invoke(app, ["transcribe", str(audio), "--format", "json"])

    assert result.exit_code == 0
    prepare_mock.assert_called_once()
