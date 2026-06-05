"""Tests for the faster-whisper backend mapping.

Since faster-whisper is an optional heavy dependency, these tests
mock the faster_whisper module import and verify the mapping from
``Segment.words`` into ``TranscriptSegment``.
"""

from dataclasses import dataclass
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from vocal_analyzer.engine._whisper_faster import (
    _MODEL_CACHE,
    _MODEL_CACHE_MAX_SIZE,
    _MODEL_CONSTRUCTION_LOCKS,
    _require_faster_whisper,
    clear_whisper_model_cache,
    transcribe_faster_whisper,
)
from vocal_analyzer.engine.transcription import transcribe_audio
from vocal_analyzer.engine.transcription_errors import (
    TranscriptionPayloadError,
    WhisperNotAvailableError,
)


@dataclass
class _FakeWord:
    start: float | None
    end: float | None
    word: str
    probability: float = 1.0


@dataclass
class _FakeSegment:
    text: str
    words: list[_FakeWord] | None


def _make_mock_faster_whisper(segments: list[_FakeSegment]) -> MagicMock:
    mock_module = MagicMock()
    mock_model = MagicMock()
    mock_module.WhisperModel.return_value = mock_model
    mock_model.transcribe.side_effect = lambda *_args, **_kwargs: (
        iter(segments),
        MagicMock(),
    )
    return mock_module


@pytest.fixture(autouse=True)
def _clear_whisper_cache():
    clear_whisper_model_cache()
    yield
    clear_whisper_model_cache()


def test_require_faster_whisper_raises_when_not_installed():
    # ``_require_faster_whisper`` imports via ``importlib.import_module``, which
    # bypasses ``builtins.__import__``. Patch the import_module call the impl
    # actually uses so the missing-dependency path is exercised regardless of
    # whether faster-whisper happens to be installed in this environment.
    with (
        patch(
            "vocal_analyzer.engine._whisper_faster.importlib.import_module",
            side_effect=ImportError("not installed"),
        ),
        pytest.raises(WhisperNotAvailableError, match="faster-whisper is not installed"),
    ):
        _require_faster_whisper()


def test_transcribe_extracts_word_segments():
    segments = [
        _FakeSegment(
            text=" hello world",
            words=[
                _FakeWord(start=0.5, end=1.0, word=" hello"),
                _FakeWord(start=1.1, end=1.6, word=" world"),
            ],
        )
    ]
    mock_module = _make_mock_faster_whisper(segments)

    with patch(
        "vocal_analyzer.engine._whisper_faster._require_faster_whisper",
        return_value=mock_module,
    ):
        result = transcribe_faster_whisper(Path("test.wav"), "base")

    assert result.full_text == "hello world"
    assert len(result.segments) == 2
    assert result.segments[0].text == "hello"
    assert result.segments[0].start == 0.5
    assert result.segments[0].end == 1.0
    assert result.segments[1].text == "world"
    assert result.model_name == "base"
    assert result.vowel_formants == []
    mock_module.WhisperModel.assert_called_once_with(
        "base", device="cpu", compute_type="int8"
    )
    mock_model = mock_module.WhisperModel.return_value
    mock_model.transcribe.assert_called_once_with(
        "test.wav", word_timestamps=True, beam_size=1
    )


def test_transcribe_handles_empty_generator():
    mock_module = _make_mock_faster_whisper([])

    with patch(
        "vocal_analyzer.engine._whisper_faster._require_faster_whisper",
        return_value=mock_module,
    ):
        result = transcribe_faster_whisper(Path("silence.wav"), "tiny")

    assert result.full_text == ""
    assert result.segments == []
    assert result.model_name == "tiny"


def test_transcribe_handles_multiple_segments():
    segments = [
        _FakeSegment(
            text=" one",
            words=[_FakeWord(start=0.0, end=0.3, word=" one")],
        ),
        _FakeSegment(
            text=" two three",
            words=[
                _FakeWord(start=0.5, end=0.8, word=" two"),
                _FakeWord(start=1.0, end=1.4, word=" three"),
            ],
        ),
    ]
    mock_module = _make_mock_faster_whisper(segments)

    with patch(
        "vocal_analyzer.engine._whisper_faster._require_faster_whisper",
        return_value=mock_module,
    ):
        result = transcribe_faster_whisper(Path("test.wav"), "small")

    assert len(result.segments) == 3
    assert result.segments[2].text == "three"
    assert result.segments[2].start == 1.0
    assert result.full_text == "one two three"


def test_transcribe_raises_payload_error_on_none_words_list():
    segments = [_FakeSegment(text="hi", words=None)]
    mock_module = _make_mock_faster_whisper(segments)

    with (
        patch(
            "vocal_analyzer.engine._whisper_faster._require_faster_whisper",
            return_value=mock_module,
        ),
        pytest.raises(TranscriptionPayloadError, match="missing word timestamps"),
    ):
        transcribe_faster_whisper(Path("test.wav"), "tiny")


def test_transcribe_raises_payload_error_on_none_timings():
    segments = [
        _FakeSegment(
            text=" hi",
            words=[_FakeWord(start=None, end=None, word=" hi")],
        )
    ]
    mock_module = _make_mock_faster_whisper(segments)

    with (
        patch(
            "vocal_analyzer.engine._whisper_faster._require_faster_whisper",
            return_value=mock_module,
        ),
        pytest.raises(TranscriptionPayloadError, match="missing start/end"),
    ):
        transcribe_faster_whisper(Path("test.wav"), "tiny")


def test_transcribe_rounds_timestamps_to_millisecond():
    segments = [
        _FakeSegment(
            text=" word",
            words=[_FakeWord(start=0.123456, end=0.987654, word=" word")],
        )
    ]
    mock_module = _make_mock_faster_whisper(segments)

    with patch(
        "vocal_analyzer.engine._whisper_faster._require_faster_whisper",
        return_value=mock_module,
    ):
        result = transcribe_faster_whisper(Path("test.wav"), "tiny")

    assert result.segments[0].start == 0.123
    assert result.segments[0].end == 0.988


def test_transcribe_audio_rejects_unsupported_model():
    with pytest.raises(ValueError, match="Unsupported model"):
        transcribe_audio(Path("test.wav"), model_name="large")


def test_transcribe_audio_forwards_to_faster_whisper():
    fake_result = object()
    with patch(
        "vocal_analyzer.engine.transcription.transcribe_faster_whisper",
        return_value=fake_result,
    ) as forwarded:
        result = transcribe_audio(
            Path("clip.wav"),
            model_name="tiny",
            backend="faster-whisper",
        )

    assert result is fake_result
    forwarded.assert_called_once_with(Path("clip.wav"), "tiny")


def test_transcribe_reuses_cached_model_for_same_key():
    segments = [
        _FakeSegment(
            text=" hello",
            words=[_FakeWord(start=0.0, end=0.4, word=" hello")],
        )
    ]
    mock_module = _make_mock_faster_whisper(segments)

    with patch(
        "vocal_analyzer.engine._whisper_faster._require_faster_whisper",
        return_value=mock_module,
    ):
        first = transcribe_faster_whisper(Path("one.wav"), "tiny")
        second = transcribe_faster_whisper(Path("two.wav"), "tiny")

    assert first.full_text == "hello"
    assert second.full_text == "hello"
    mock_module.WhisperModel.assert_called_once_with(
        "tiny", device="cpu", compute_type="int8"
    )
    mock_model = mock_module.WhisperModel.return_value
    assert mock_model.transcribe.call_count == 2


def test_transcribe_constructs_different_model_names_separately():
    segments = [
        _FakeSegment(
            text=" hi",
            words=[_FakeWord(start=0.0, end=0.2, word=" hi")],
        )
    ]
    mock_module = _make_mock_faster_whisper(segments)

    with patch(
        "vocal_analyzer.engine._whisper_faster._require_faster_whisper",
        return_value=mock_module,
    ):
        transcribe_faster_whisper(Path("tiny.wav"), "tiny")
        transcribe_faster_whisper(Path("base.wav"), "base")

    assert mock_module.WhisperModel.call_count == 2
    mock_module.WhisperModel.assert_any_call(
        "tiny", device="cpu", compute_type="int8"
    )
    mock_module.WhisperModel.assert_any_call(
        "base", device="cpu", compute_type="int8"
    )


def test_transcribe_evicts_previous_model_when_model_name_changes():
    segments = [
        _FakeSegment(
            text=" hi",
            words=[_FakeWord(start=0.0, end=0.2, word=" hi")],
        )
    ]
    mock_module = _make_mock_faster_whisper(segments)

    with patch(
        "vocal_analyzer.engine._whisper_faster._require_faster_whisper",
        return_value=mock_module,
    ):
        transcribe_faster_whisper(Path("tiny-1.wav"), "tiny")
        transcribe_faster_whisper(Path("base.wav"), "base")
        transcribe_faster_whisper(Path("tiny-2.wav"), "tiny")

    assert mock_module.WhisperModel.call_count == 3
    # Cache holds only the most-recent key, so a regression that lifted
    # _MODEL_CACHE_MAX_SIZE above 1 (or skipped the popitem eviction)
    # would leave both 'tiny' and 'base' cached and fail this check.
    assert len(_MODEL_CACHE) == _MODEL_CACHE_MAX_SIZE
    assert next(reversed(_MODEL_CACHE)) == ("tiny", "cpu", "int8")


def test_failed_model_load_does_not_leak_construction_lock():
    mock_module = MagicMock()
    mock_module.WhisperModel.side_effect = [
        RuntimeError("model load failed"),
        MagicMock(transcribe=MagicMock(return_value=(iter([]), MagicMock()))),
    ]

    with patch(
        "vocal_analyzer.engine._whisper_faster._require_faster_whisper",
        return_value=mock_module,
    ):
        with pytest.raises(RuntimeError, match="model load failed"):
            transcribe_faster_whisper(Path("first.wav"), "tiny")
        assert ("tiny", "cpu", "int8") not in _MODEL_CONSTRUCTION_LOCKS

        transcribe_faster_whisper(Path("second.wav"), "tiny")

    assert mock_module.WhisperModel.call_count == 2


def test_clear_whisper_model_cache_forces_reconstruction():
    segments = [
        _FakeSegment(
            text=" hi",
            words=[_FakeWord(start=0.0, end=0.2, word=" hi")],
        )
    ]
    mock_module = _make_mock_faster_whisper(segments)

    with patch(
        "vocal_analyzer.engine._whisper_faster._require_faster_whisper",
        return_value=mock_module,
    ):
        transcribe_faster_whisper(Path("one.wav"), "tiny")
        clear_whisper_model_cache()
        transcribe_faster_whisper(Path("two.wav"), "tiny")

    assert mock_module.WhisperModel.call_count == 2
