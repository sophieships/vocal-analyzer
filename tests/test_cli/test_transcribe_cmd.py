"""Tests for the transcribe CLI command."""

import math
from unittest.mock import MagicMock, patch

import numpy as np
import pytest
from typer.testing import CliRunner

from vocal_analyzer.cli.app import app
from vocal_analyzer.cli.config import UserConfig
from vocal_analyzer.engine.formant_analysis import PreparedFormantAnalysis, select_formant_ceiling
from vocal_analyzer.engine.transcription import (
    TranscriptionPayloadError,
    WhisperNotAvailableError,
)
from vocal_analyzer.models.results import PitchResult
from vocal_analyzer.models.transcription import (
    TranscriptResult,
    TranscriptSegment,
    VowelFormant,
)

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
            "vocal_analyzer.engine.pitch.extract_pitch",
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
    # voiced_times is now a required positional (third argument), not a
    # kwarg — see issue #83. Asserting on the positional position guards
    # against a future refactor that re-introduces a None default.
    assert np.array_equal(
        segment_formants_mock.call_args.args[2],
        np.array([0.1, 0.2, 0.3]),
    )


def test_transcribe_invalid_model(tmp_path):
    """Unsupported model names hit the real SUPPORTED_MODELS guard.

    The guard fires at the top of transcribe_audio (transcription.py:110-113),
    before any backend import or audio loading, so no stub is needed — the
    empty touch()'d wav is never read. Patching transcribe_audio here would
    bypass the very validation this test is named for.
    """
    audio = tmp_path / "test.wav"
    audio.touch()

    result = runner.invoke(app, ["transcribe", str(audio), "--model", "huge"])

    assert result.exit_code != 0
    assert "Unsupported model" in result.output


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
            return_value=UserConfig(
                whisper_model="small",
                whisper_backend="faster-whisper",
            ),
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
            "vocal_analyzer.engine.pitch.extract_pitch",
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
    assert transcribe_mock.call_args.kwargs["backend"] == "faster-whisper"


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
            "vocal_analyzer.engine.pitch.extract_pitch",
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


def test_transcribe_backend_flag_overrides_configured_backend(tmp_path):
    audio = tmp_path / "test.wav"
    audio.touch()

    mock_transcript = TranscriptResult(
        full_text="hi",
        segments=[TranscriptSegment(text="hi", start=0.0, end=0.2)],
        model_name="small",
        vowel_formants=[],
        backend_name="mlx",
    )
    pitch_result, voiced_info = _stub_pitch_extraction()

    with (
        patch(
            "vocal_analyzer.cli.transcribe_cmd.load_config",
            return_value=UserConfig(
                whisper_model="small",
                whisper_backend="faster-whisper",
            ),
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
            "vocal_analyzer.engine.pitch.extract_pitch",
            return_value=(pitch_result, voiced_info),
        ),
        patch(
            "vocal_analyzer.engine.vowel_formants.extract_segment_formants",
            return_value=[],
        ),
    ):
        result = runner.invoke(
            app,
            [
                "transcribe",
                str(audio),
                "--backend",
                "mlx",
                "--format",
                "json",
            ],
        )

    assert result.exit_code == 0, result.output
    assert transcribe_mock.call_args.kwargs["backend"] == "mlx"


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
            "vocal_analyzer.engine.pitch.extract_pitch",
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
                # voiced_times must be a real ndarray; the empty array
                # represents "silent recording, no voiced frames" and
                # passes the #83 boundary validation in
                # extract_segment_formants.
                MagicMock(voiced_times=np.array([], dtype=float)),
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


def test_transcribe_rich_renders_per_word_formant_table(tmp_path):
    """The default (rich) output path should render a per-word formant
    table without crashing when vowel_formants are present. Pre-#50 this
    code path had no test, so a regression in the Rich Table construction
    would only be caught manually."""
    audio = tmp_path / "test.wav"
    audio.touch()

    transcript = TranscriptResult(
        full_text="hello world",
        segments=[
            TranscriptSegment(text="hello", start=0.0, end=0.4),
            TranscriptSegment(text="world", start=0.5, end=0.9),
        ],
        model_name="base",
        vowel_formants=[],
    )
    vowel_formants = [
        VowelFormant(
            segment=transcript.segments[0],
            f1_median=520.0,
            f2_median=1850.0,
            f3_median=2700.0,
            num_frames=12,
        ),
        VowelFormant(
            segment=transcript.segments[1],
            f1_median=480.0,
            f2_median=1790.0,
            f3_median=2650.0,
            num_frames=10,
        ),
    ]
    voiced_info = MagicMock(voiced_times=np.array([0.05, 0.15, 0.25, 0.6, 0.7, 0.8]))

    with (
        patch(
            "vocal_analyzer.engine.transcription.transcribe_audio",
            return_value=transcript,
        ),
        patch(
            "vocal_analyzer.engine.audio.load_audio",
            return_value=MagicMock(),
        ),
        patch(
            "vocal_analyzer.engine.pitch.extract_pitch",
            return_value=(
                PitchResult(
                    mean=190.0,
                    median=188.0,
                    min=170.0,
                    max=210.0,
                    std_dev=8.0,
                    range=40.0,
                    percentage_voiced=1.0,
                    std_dev_semitones=1.1,
                ),
                voiced_info,
            ),
        ),
        patch(
            "vocal_analyzer.engine.vowel_formants.extract_segment_formants",
            return_value=vowel_formants,
        ),
    ):
        result = runner.invoke(app, ["transcribe", str(audio)])

    assert result.exit_code == 0
    # The Rich table renders both word texts and a header row.
    assert "hello" in result.output
    assert "world" in result.output
    # F1 values are formatted as integers in the table.
    assert "520" in result.output
    assert "480" in result.output
    # The resonance summary block should appear.
    assert "Resonance Summary" in result.output


def test_transcribe_unexpected_engine_error_exits_cleanly(tmp_path):
    """An unexpected exception inside the engine should produce a one-line
    error message and exit code 1, not a Python traceback."""
    audio = tmp_path / "test.wav"
    audio.touch()

    transcript = TranscriptResult(
        full_text="hi",
        segments=[TranscriptSegment(text="hi", start=0.0, end=0.2)],
        model_name="base",
        vowel_formants=[],
    )

    with (
        patch(
            "vocal_analyzer.engine.transcription.transcribe_audio",
            return_value=transcript,
        ),
        patch(
            "vocal_analyzer.engine.audio.load_audio",
            return_value=MagicMock(),
        ),
        patch(
            "vocal_analyzer.engine.pitch.extract_pitch",
            return_value=(
                PitchResult(
                    mean=200.0,
                    median=200.0,
                    min=180.0,
                    max=220.0,
                    std_dev=5.0,
                    range=40.0,
                    percentage_voiced=1.0,
                    std_dev_semitones=1.0,
                ),
                MagicMock(voiced_times=np.array([0.0, 0.1, 0.2])),
            ),
        ),
        patch(
            "vocal_analyzer.engine.vowel_formants.extract_segment_formants",
            side_effect=RuntimeError("synthetic engine fault"),
        ),
    ):
        result = runner.invoke(app, ["transcribe", str(audio)])

    assert result.exit_code == 1
    assert "Transcription failed unexpectedly" in result.output
    assert "RuntimeError" in result.output
    assert "synthetic engine fault" in result.output


def test_transcribe_payload_error_shows_friendly_hint(tmp_path):
    """Typed payload contract failures should keep the CLI-specific guidance."""
    audio = tmp_path / "test.wav"
    audio.touch()

    with patch(
        "vocal_analyzer.engine.transcription.transcribe_audio",
        side_effect=TranscriptionPayloadError("missing required key 'start'"),
    ):
        result = runner.invoke(app, ["transcribe", str(audio)])

    assert result.exit_code == 1
    assert "Whisper returned an unexpected payload format" in result.output
    assert "uv sync --extra" in result.output
    assert "transcribe" in result.output
    assert "Transcription failed unexpectedly" not in result.output
