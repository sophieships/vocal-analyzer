"""Tests for the MLX Whisper backend mapping."""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from vocal_analyzer.engine._whisper_mlx import (
    _model_repo_for_size,
    _require_mlx_whisper,
    transcribe_mlx_whisper,
)
from vocal_analyzer.engine.transcription_errors import (
    TranscriptionPayloadError,
    WhisperNotAvailableError,
)


def _make_mock_mlx_whisper(payload: dict) -> MagicMock:
    mock_module = MagicMock()
    mock_module.transcribe.return_value = payload
    return mock_module


def test_require_mlx_whisper_raises_when_not_installed():
    with (
        patch(
            "vocal_analyzer.engine._whisper_mlx.importlib.import_module",
            side_effect=ImportError("not installed"),
        ),
        pytest.raises(WhisperNotAvailableError, match="mlx-whisper is not installed"),
    ):
        _require_mlx_whisper()


def test_model_repo_for_size_maps_public_size_to_hf_repo():
    assert _model_repo_for_size("small") == "mlx-community/whisper-small-mlx"


def test_model_repo_for_size_rejects_unknown_size():
    with pytest.raises(ValueError, match="Unsupported MLX Whisper model"):
        _model_repo_for_size("large")


def test_transcribe_extracts_word_segments():
    payload = {
        "text": " hello world",
        "segments": [
            {
                "text": " hello world",
                "words": [
                    {"word": " hello", "start": 0.123456, "end": 0.56789},
                    {"word": " world", "start": 0.7, "end": 1.2},
                ],
            }
        ],
    }
    mock_module = _make_mock_mlx_whisper(payload)

    with patch(
        "vocal_analyzer.engine._whisper_mlx._require_mlx_whisper",
        return_value=mock_module,
    ):
        result = transcribe_mlx_whisper(Path("clip.wav"), "small")

    assert result.full_text == "hello world"
    assert result.model_name == "small"
    assert result.backend_name == "mlx"
    assert result.vowel_formants == []
    assert len(result.segments) == 2
    assert result.segments[0].text == "hello"
    assert result.segments[0].start == 0.123
    assert result.segments[0].end == 0.568
    assert result.segments[1].text == "world"
    mock_module.transcribe.assert_called_once_with(
        "clip.wav",
        path_or_hf_repo="mlx-community/whisper-small-mlx",
        word_timestamps=True,
        verbose=None,
    )


def test_transcribe_handles_empty_words():
    payload = {"text": "", "segments": []}
    mock_module = _make_mock_mlx_whisper(payload)

    with patch(
        "vocal_analyzer.engine._whisper_mlx._require_mlx_whisper",
        return_value=mock_module,
    ):
        result = transcribe_mlx_whisper(Path("silence.wav"), "tiny")

    assert result.full_text == ""
    assert result.segments == []


def test_transcribe_raises_payload_error_on_missing_words_list():
    payload = {"text": "hi", "segments": [{"text": "hi"}]}
    mock_module = _make_mock_mlx_whisper(payload)

    with (
        patch(
            "vocal_analyzer.engine._whisper_mlx._require_mlx_whisper",
            return_value=mock_module,
        ),
        pytest.raises(TranscriptionPayloadError, match="missing word timestamps"),
    ):
        transcribe_mlx_whisper(Path("clip.wav"), "tiny")


def test_transcribe_raises_payload_error_on_missing_timings():
    payload = {
        "text": "hi",
        "segments": [{"text": "hi", "words": [{"word": "hi", "start": 0.0}]}],
    }
    mock_module = _make_mock_mlx_whisper(payload)

    with (
        patch(
            "vocal_analyzer.engine._whisper_mlx._require_mlx_whisper",
            return_value=mock_module,
        ),
        pytest.raises(TranscriptionPayloadError, match="missing 'end'"),
    ):
        transcribe_mlx_whisper(Path("clip.wav"), "tiny")


def test_transcribe_raises_payload_error_on_non_numeric_timing():
    payload = {
        "text": "hi",
        "segments": [
            {
                "text": "hi",
                "words": [{"word": "hi", "start": "soon", "end": 1.0}],
            }
        ],
    }
    mock_module = _make_mock_mlx_whisper(payload)

    with (
        patch(
            "vocal_analyzer.engine._whisper_mlx._require_mlx_whisper",
            return_value=mock_module,
        ),
        pytest.raises(TranscriptionPayloadError, match="non-numeric"),
    ):
        transcribe_mlx_whisper(Path("clip.wav"), "tiny")
