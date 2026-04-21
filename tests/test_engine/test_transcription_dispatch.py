"""Tests for the backend dispatch in vocal_analyzer.engine.transcription.

The dispatcher is what selects openai-whisper vs faster-whisper. These
tests patch both backend implementations so we can verify routing
without needing either package installed.
"""

from pathlib import Path
from unittest.mock import patch

import pytest

from vocal_analyzer.engine.transcription import (
    DEFAULT_BACKEND,
    SUPPORTED_BACKENDS,
    transcribe_audio,
)
from vocal_analyzer.models.transcription import TranscriptResult


def _fake_result(backend_label: str) -> TranscriptResult:
    return TranscriptResult(
        full_text=backend_label,
        segments=[],
        model_name="tiny",
        vowel_formants=[],
    )


def test_default_backend_is_faster_whisper():
    assert DEFAULT_BACKEND == "faster-whisper"
    assert "openai-whisper" in SUPPORTED_BACKENDS
    assert "faster-whisper" in SUPPORTED_BACKENDS


def test_dispatch_defaults_to_faster_whisper(monkeypatch):
    monkeypatch.delenv("VOCAL_WHISPER_BACKEND", raising=False)
    with (
        patch(
            "vocal_analyzer.engine.transcription.transcribe_openai_whisper",
            return_value=_fake_result("openai"),
        ) as openai_fn,
        patch(
            "vocal_analyzer.engine.transcription.transcribe_faster_whisper",
            return_value=_fake_result("faster"),
        ) as faster_fn,
    ):
        result = transcribe_audio(Path("test.wav"), model_name="tiny")

    assert result.full_text == "faster"
    faster_fn.assert_called_once_with(Path("test.wav"), "tiny")
    openai_fn.assert_not_called()


def test_dispatch_honors_explicit_backend_kwarg(monkeypatch):
    monkeypatch.delenv("VOCAL_WHISPER_BACKEND", raising=False)
    with (
        patch(
            "vocal_analyzer.engine.transcription.transcribe_openai_whisper",
            return_value=_fake_result("openai"),
        ) as openai_fn,
        patch(
            "vocal_analyzer.engine.transcription.transcribe_faster_whisper",
            return_value=_fake_result("faster"),
        ) as faster_fn,
    ):
        result = transcribe_audio(
            Path("test.wav"), model_name="tiny", backend="faster-whisper"
        )

    assert result.full_text == "faster"
    faster_fn.assert_called_once_with(Path("test.wav"), "tiny")
    openai_fn.assert_not_called()


def test_dispatch_honors_env_var(monkeypatch):
    monkeypatch.setenv("VOCAL_WHISPER_BACKEND", "faster-whisper")
    with (
        patch(
            "vocal_analyzer.engine.transcription.transcribe_openai_whisper",
            return_value=_fake_result("openai"),
        ) as openai_fn,
        patch(
            "vocal_analyzer.engine.transcription.transcribe_faster_whisper",
            return_value=_fake_result("faster"),
        ) as faster_fn,
    ):
        result = transcribe_audio(Path("test.wav"), model_name="tiny")

    assert result.full_text == "faster"
    faster_fn.assert_called_once()
    openai_fn.assert_not_called()


def test_explicit_kwarg_overrides_env_var(monkeypatch):
    monkeypatch.setenv("VOCAL_WHISPER_BACKEND", "faster-whisper")
    with (
        patch(
            "vocal_analyzer.engine.transcription.transcribe_openai_whisper",
            return_value=_fake_result("openai"),
        ),
        patch(
            "vocal_analyzer.engine.transcription.transcribe_faster_whisper",
            return_value=_fake_result("faster"),
        ),
    ):
        result = transcribe_audio(
            Path("test.wav"), model_name="tiny", backend="openai-whisper"
        )

    assert result.full_text == "openai"


def test_empty_env_var_falls_back_to_default(monkeypatch):
    """An accidentally-empty env var must not become an invalid backend name."""
    monkeypatch.setenv("VOCAL_WHISPER_BACKEND", "")
    with (
        patch(
            "vocal_analyzer.engine.transcription.transcribe_faster_whisper",
            return_value=_fake_result("faster"),
        ) as faster_fn,
    ):
        transcribe_audio(Path("test.wav"), model_name="tiny")

    faster_fn.assert_called_once()


def test_unknown_backend_raises_value_error(monkeypatch):
    monkeypatch.delenv("VOCAL_WHISPER_BACKEND", raising=False)
    with pytest.raises(ValueError, match="Unsupported transcription backend"):
        transcribe_audio(Path("test.wav"), model_name="tiny", backend="whisper-xyz")


def test_unknown_env_var_raises_value_error(monkeypatch):
    monkeypatch.setenv("VOCAL_WHISPER_BACKEND", "whisper-xyz")
    with pytest.raises(ValueError, match="Unsupported transcription backend"):
        transcribe_audio(Path("test.wav"), model_name="tiny")


def test_model_validation_happens_before_dispatch(monkeypatch):
    """Invalid model name is rejected before either backend is called."""
    monkeypatch.delenv("VOCAL_WHISPER_BACKEND", raising=False)
    with (
        patch(
            "vocal_analyzer.engine.transcription.transcribe_openai_whisper"
        ) as openai_fn,
        patch(
            "vocal_analyzer.engine.transcription.transcribe_faster_whisper"
        ) as faster_fn,
        pytest.raises(ValueError, match="Unsupported model"),
    ):
        transcribe_audio(Path("test.wav"), model_name="large")

    openai_fn.assert_not_called()
    faster_fn.assert_not_called()
