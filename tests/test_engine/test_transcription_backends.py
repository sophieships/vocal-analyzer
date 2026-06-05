"""Backend resolution tests for the public transcription facade."""

from pathlib import Path
from unittest.mock import patch

import pytest

from vocal_analyzer.engine.transcription import (
    resolve_whisper_backend,
    transcribe_audio,
)
from vocal_analyzer.engine.transcription_errors import WhisperNotAvailableError


def test_resolve_auto_prefers_mlx_on_macos_arm64_when_installed():
    with (
        patch("vocal_analyzer.engine.transcription._is_macos_arm64", return_value=True),
        patch(
            "vocal_analyzer.engine.transcription._is_mlx_whisper_installed",
            return_value=True,
        ),
    ):
        assert resolve_whisper_backend("auto") == "mlx"


def test_resolve_auto_falls_back_to_faster_whisper_when_mlx_missing():
    with (
        patch("vocal_analyzer.engine.transcription._is_macos_arm64", return_value=True),
        patch(
            "vocal_analyzer.engine.transcription._is_mlx_whisper_installed",
            return_value=False,
        ),
    ):
        assert resolve_whisper_backend("auto") == "faster-whisper"


def test_resolve_auto_falls_back_to_faster_whisper_off_apple_silicon():
    with (
        patch("vocal_analyzer.engine.transcription._is_macos_arm64", return_value=False),
        patch(
            "vocal_analyzer.engine.transcription._is_mlx_whisper_installed",
            return_value=True,
        ),
    ):
        assert resolve_whisper_backend("auto") == "faster-whisper"


def test_resolve_explicit_mlx_rejects_non_apple_silicon():
    with (
        patch(
            "vocal_analyzer.engine.transcription._is_macos_arm64",
            return_value=False,
        ),
        pytest.raises(WhisperNotAvailableError, match="macOS arm64"),
    ):
        resolve_whisper_backend("mlx")


def test_resolve_explicit_mlx_rejects_missing_dependency():
    with (
        patch("vocal_analyzer.engine.transcription._is_macos_arm64", return_value=True),
        patch(
            "vocal_analyzer.engine.transcription._is_mlx_whisper_installed",
            return_value=False,
        ),
        pytest.raises(WhisperNotAvailableError, match="mlx-whisper is not installed"),
    ):
        resolve_whisper_backend("mlx")


def test_resolve_rejects_unknown_backend():
    with pytest.raises(ValueError, match="Unsupported Whisper backend"):
        resolve_whisper_backend("banana")


def test_transcribe_audio_routes_to_mlx_after_auto_resolution():
    fake_result = object()
    with (
        patch(
            "vocal_analyzer.engine.transcription.resolve_whisper_backend",
            return_value="mlx",
        ),
        patch(
            "vocal_analyzer.engine.transcription.transcribe_mlx_whisper",
            return_value=fake_result,
        ) as mlx,
    ):
        result = transcribe_audio(Path("clip.wav"), model_name="tiny")

    assert result is fake_result
    mlx.assert_called_once_with(Path("clip.wav"), "tiny")
