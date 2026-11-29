"""Tests for the MLX Whisper backend mapping."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier, Event, Lock
from unittest.mock import MagicMock, patch

import pytest

from vocal_analyzer.engine._whisper_mlx import (
    _require_mlx_whisper,
    transcribe_mlx_whisper,
)
from vocal_analyzer.engine.transcription import transcribe_audio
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

    with (
        patch("vocal_analyzer.engine.transcription._is_macos_arm64", return_value=True),
        patch("vocal_analyzer.engine.transcription.module_installed", return_value=True),
        patch(
            "vocal_analyzer.engine._whisper_mlx._require_mlx_whisper",
            return_value=mock_module,
        ),
    ):
        result = transcribe_audio(Path("clip.wav"), "small")

    assert result.full_text == "hello world"
    assert result.model_name == "small"
    assert result.backend_name == "mlx"
    assert result.method_version == "1"
    assert result.language == "en"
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
        language="en",
        condition_on_previous_text=False,
        compression_ratio_threshold=2.4,
        logprob_threshold=-1.0,
        no_speech_threshold=0.6,
    )


def test_a_words_probability_is_stored_only_when_mlx_reports_it():
    payload = {
        "text": " sure maybe",
        "segments": [
            {
                "text": " sure maybe",
                "words": [
                    {"word": " sure", "start": 0.0, "end": 0.4, "probability": 0.42},
                    {"word": " maybe", "start": 0.5, "end": 0.9},
                ],
            }
        ],
    }
    mock_module = _make_mock_mlx_whisper(payload)

    with patch(
        "vocal_analyzer.engine._whisper_mlx._require_mlx_whisper",
        return_value=mock_module,
    ):
        result = transcribe_mlx_whisper(Path("clip.wav"), "tiny")

    assert [segment.probability for segment in result.segments] == [0.42, None]
    assert result.to_dict()["segments"] == [
        {"text": "sure", "start": 0.0, "end": 0.4, "probability": 0.42},
        {"text": "maybe", "start": 0.5, "end": 0.9},
    ]


def test_a_non_numeric_word_probability_is_a_payload_error():
    payload = {
        "text": " hi",
        "segments": [
            {
                "text": " hi",
                "words": [{"word": " hi", "start": 0.0, "end": 0.2, "probability": "x"}],
            }
        ],
    }
    mock_module = _make_mock_mlx_whisper(payload)

    with (
        patch("vocal_analyzer.engine._whisper_mlx._require_mlx_whisper", return_value=mock_module),
        pytest.raises(TranscriptionPayloadError, match="word has a non-numeric 'probability'"),
    ):
        transcribe_mlx_whisper(Path("clip.wav"), "tiny")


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


def test_concurrent_transcriptions_serialize_backend_and_keep_own_segments():
    ready = Barrier(2)
    both_inside = Event()
    counting = Lock()
    active = peak = 0
    mock_module = _make_mock_mlx_whisper({})

    # The backend region runs from the mlx_whisper import to the end of transcribe.
    def import_backend():
        nonlocal active, peak
        with counting:
            active += 1
            peak = max(peak, active)
            if active == 2:
                both_inside.set()
        # Without serialization the other call enters while this one waits here.
        both_inside.wait(timeout=0.5)
        return mock_module

    def transcribe(audio, **kwargs):
        nonlocal active
        offset = 0 if audio == "first.wav" else 2
        word = f" {Path(audio).stem} "
        with counting:
            active -= 1
        return {
            "text": word,
            "segments": [
                {
                    "words": [
                        {"word": word, "start": offset + 0.123456, "end": offset + 0.56789},
                    ]
                }
            ],
        }

    def request(audio):
        ready.wait(timeout=5)
        return transcribe_mlx_whisper(Path(audio), "small")

    mock_module.transcribe.side_effect = transcribe
    with (
        patch(
            "vocal_analyzer.engine._whisper_mlx._require_mlx_whisper",
            side_effect=import_backend,
        ),
        ThreadPoolExecutor(max_workers=2) as executor,
    ):
        first, second = executor.map(request, ["first.wav", "second.wav"])

    assert peak == 1
    assert first.full_text == "first"
    assert [(s.text, s.start, s.end) for s in first.segments] == [("first", 0.123, 0.568)]
    assert second.full_text == "second"
    assert [(s.text, s.start, s.end) for s in second.segments] == [("second", 2.123, 2.568)]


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


@pytest.mark.usefixtures("network_blocked")
def test_a_cached_model_is_passed_to_mlx_as_its_cache_folder(hf_cache):
    snapshot = hf_cache("mlx-community/whisper-base-mlx", ("config.json", "weights.npz"))
    mock_module = _make_mock_mlx_whisper({"segments": [], "language": "en"})

    with patch(
        "vocal_analyzer.engine._whisper_mlx._require_mlx_whisper",
        return_value=mock_module,
    ):
        transcribe_mlx_whisper(Path("clip.wav"), "base")

    assert mock_module.transcribe.call_args.kwargs["path_or_hf_repo"] == str(snapshot)
