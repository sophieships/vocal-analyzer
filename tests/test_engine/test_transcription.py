"""Tests for the openai-whisper transcription backend.

Since openai-whisper is an optional heavy dependency, these tests mock it.
Backend dispatch tests live in ``test_transcription_dispatch.py``.
"""

import builtins
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from vocal_analyzer.engine._whisper_openai import _require_whisper
from vocal_analyzer.engine.transcription import (
    TranscriptionPayloadError,
    WhisperNotAvailableError,
    transcribe_audio,
)


def test_require_whisper_raises_when_not_installed():
    with patch.dict("sys.modules", {"whisper": None}), pytest.raises(
        WhisperNotAvailableError, match="not installed"
    ):
        _require_whisper()


def test_require_whisper_preserves_import_cause():
    real_import = builtins.__import__

    def _broken_import(name, *args, **kwargs):
        if name == "whisper":
            raise ImportError("torch missing")
        return real_import(name, *args, **kwargs)

    with (
        patch("builtins.__import__", side_effect=_broken_import),
        pytest.raises(WhisperNotAvailableError, match="not installed") as exc_info,
    ):
        _require_whisper()

    assert isinstance(exc_info.value.__cause__, ImportError)
    assert "torch missing" in str(exc_info.value.__cause__)


def test_transcribe_rejects_unsupported_model():
    with pytest.raises(ValueError, match="Unsupported model"):
        transcribe_audio(Path("test.wav"), model_name="large")


def test_transcribe_extracts_word_segments():
    mock_whisper = MagicMock()
    mock_model = MagicMock()
    mock_whisper.load_model.return_value = mock_model
    mock_model.transcribe.return_value = {
        "text": "  hello world  ",
        "segments": [
            {
                "words": [
                    {"word": " hello", "start": 0.5, "end": 1.0},
                    {"word": " world", "start": 1.1, "end": 1.6},
                ]
            }
        ],
    }

    with patch(
        "vocal_analyzer.engine._whisper_openai._require_whisper", return_value=mock_whisper
    ):
        result = transcribe_audio(
            Path("test.wav"), model_name="base", backend="openai-whisper"
        )

    assert result.full_text == "hello world"
    assert len(result.segments) == 2
    assert result.segments[0].text == "hello"
    assert result.segments[0].start == 0.5
    assert result.segments[0].end == 1.0
    assert result.segments[1].text == "world"
    assert result.model_name == "base"
    assert result.vowel_formants == []
    mock_model.transcribe.assert_called_once_with(
        "test.wav", word_timestamps=True
    )


def test_transcribe_handles_empty_segments():
    mock_whisper = MagicMock()
    mock_model = MagicMock()
    mock_whisper.load_model.return_value = mock_model
    mock_model.transcribe.return_value = {
        "text": "",
        "segments": [],
    }

    with patch(
        "vocal_analyzer.engine._whisper_openai._require_whisper", return_value=mock_whisper
    ):
        result = transcribe_audio(
            Path("silence.wav"), model_name="tiny", backend="openai-whisper"
        )

    assert result.full_text == ""
    assert result.segments == []
    assert result.model_name == "tiny"


def test_transcribe_raises_payload_error_when_word_keys_missing():
    """A misconfigured Whisper version that omits start/end on a word
    payload now produces a clear TranscriptionPayloadError instead of
    a bare KeyError from inside the segment loop."""
    mock_whisper = MagicMock()
    mock_model = MagicMock()
    mock_whisper.load_model.return_value = mock_model
    mock_model.transcribe.return_value = {
        "text": "hello",
        "segments": [
            {"words": [{"word": "hello"}]},  # missing start/end
        ],
    }

    with (
        patch(
            "vocal_analyzer.engine._whisper_openai._require_whisper", return_value=mock_whisper
        ),
        pytest.raises(TranscriptionPayloadError, match="missing required key"),
    ):
        transcribe_audio(Path("test.wav"), model_name="base", backend="openai-whisper")


def test_transcribe_handles_multiple_segments():
    mock_whisper = MagicMock()
    mock_model = MagicMock()
    mock_whisper.load_model.return_value = mock_model
    mock_model.transcribe.return_value = {
        "text": "one two three",
        "segments": [
            {"words": [{"word": "one", "start": 0.0, "end": 0.3}]},
            {"words": [
                {"word": "two", "start": 0.5, "end": 0.8},
                {"word": "three", "start": 1.0, "end": 1.4},
            ]},
        ],
    }

    with patch(
        "vocal_analyzer.engine._whisper_openai._require_whisper", return_value=mock_whisper
    ):
        result = transcribe_audio(
            Path("test.wav"), model_name="small", backend="openai-whisper"
        )

    assert len(result.segments) == 3
    assert result.segments[2].text == "three"
    assert result.segments[2].start == 1.0
