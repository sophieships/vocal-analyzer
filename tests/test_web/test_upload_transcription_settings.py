"""Upload form fields that choose how the take is transcribed."""

from __future__ import annotations

from contextlib import ExitStack
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

from tests.helpers.web_api import (
    PRESENTATION,
    WEB_EXTRACT_TIMELINE,
    WEB_RUN_WORKSPACE_ANALYSIS,
    WEB_RUNTIME,
    _FakeAnalysisResult,
    _FakeTimeline,
)
from vocal_analyzer.config import UserConfig


def test_upload_forwards_explicit_model_to_transcription(client):
    """`model` and `alignment_language` form fields reach `transcribe_audio`."""
    captured: dict[str, object] = {}

    transcript = SimpleNamespace(
        full_text="hello",
        segments=[SimpleNamespace(text="hello", start=0.0, end=0.5)],
        model_name="tiny",
        backend_name="faster-whisper",
        vowel_formants=[],
        to_dict=lambda: {
            "full_text": "hello",
            "segments": [{"text": "hello", "start": 0.0, "end": 0.5}],
            "model_name": "tiny",
            "backend_name": "faster-whisper",
            "vowel_formants": [],
        },
    )

    def fake_transcribe_audio(path, model_name="base", backend="auto", language="en"):
        captured["model_name"] = model_name
        captured["backend"] = backend
        captured["language"] = language
        return transcript

    with ExitStack() as stack:
        stack.enter_context(patch(f"{WEB_RUNTIME}.load_audio", return_value=object()))
        stack.enter_context(
            patch(
                WEB_RUN_WORKSPACE_ANALYSIS,
                return_value=_FakeAnalysisResult(),
            )
        )
        stack.enter_context(patch(WEB_EXTRACT_TIMELINE, return_value=_FakeTimeline()))
        stack.enter_context(patch(f"{PRESENTATION}.generate_summary", return_value="ok"))
        stack.enter_context(
            patch(
                "vocal_analyzer.engine.transcription.transcribe_audio",
                side_effect=fake_transcribe_audio,
            )
        )
        stack.enter_context(
            patch(
                "vocal_analyzer.engine.vowel_formants.extract_segment_formants",
                return_value=[],
            )
        )
        resp = client.post(
            "/api/v1/jobs",
            files={"file": ("voice.wav", BytesIO(b"RIFF....WAVE"), "audio/wav")},
            data={"model": "tiny", "alignment_language": "fr"},
        )

    assert resp.status_code == 200
    assert captured["model_name"] == "tiny"
    assert captured["backend"] == "auto"
    assert captured["language"] == "fr"


def test_upload_uses_configured_default_when_model_omitted(client):
    """Without a model field, the upload route should fall back to user config."""
    captured: dict[str, object] = {}

    transcript = SimpleNamespace(
        full_text="hi",
        segments=[SimpleNamespace(text="hi", start=0.0, end=0.2)],
        model_name="small",
        backend_name="mlx",
        vowel_formants=[],
        to_dict=lambda: {
            "full_text": "hi",
            "segments": [{"text": "hi", "start": 0.0, "end": 0.2}],
            "model_name": "small",
            "backend_name": "mlx",
            "vowel_formants": [],
        },
    )

    def fake_transcribe_audio(path, model_name="base", backend="auto", language="en"):
        captured["model_name"] = model_name
        captured["backend"] = backend
        captured["language"] = language
        return transcript

    with ExitStack() as stack:
        stack.enter_context(
            patch(
                f"{WEB_RUNTIME}.load_config",
                return_value=UserConfig(whisper_model="small", whisper_backend="mlx"),
            )
        )
        stack.enter_context(patch(f"{WEB_RUNTIME}.load_audio", return_value=object()))
        stack.enter_context(
            patch(
                WEB_RUN_WORKSPACE_ANALYSIS,
                return_value=_FakeAnalysisResult(),
            )
        )
        stack.enter_context(patch(WEB_EXTRACT_TIMELINE, return_value=_FakeTimeline()))
        stack.enter_context(patch(f"{PRESENTATION}.generate_summary", return_value="ok"))
        stack.enter_context(
            patch(
                "vocal_analyzer.engine.transcription.transcribe_audio",
                side_effect=fake_transcribe_audio,
            )
        )
        stack.enter_context(
            patch(
                "vocal_analyzer.engine.vowel_formants.extract_segment_formants",
                return_value=[],
            )
        )
        resp = client.post(
            "/api/v1/jobs",
            files={"file": ("voice.wav", BytesIO(b"RIFF....WAVE"), "audio/wav")},
        )

    assert resp.status_code == 200
    assert captured["model_name"] == "small"
    assert captured["backend"] == "mlx"
