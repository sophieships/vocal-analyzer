"""Whisper output over humming and chanting: what is kept, and the wordless stretches."""

from dataclasses import dataclass
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np

from vocal_analyzer.engine._whisper_faster import _MODEL_CACHE
from vocal_analyzer.engine.transcript_cleanup import (
    WhisperSegment,
    WhisperWord,
    find_non_speech_spans,
    kept_words,
)
from vocal_analyzer.engine.transcription import transcribe_audio
from vocal_analyzer.models.transcription import (
    NonSpeechSpan,
    TranscriptResult,
    TranscriptSegment,
)


def _segment(words, *, cr=1.2, lp=-0.3, ns=0.1):
    return {
        "text": "".join(w[0] for w in words),
        "compression_ratio": cr,
        "avg_logprob": lp,
        "no_speech_prob": ns,
        "words": [{"word": text, "start": start, "end": end} for text, start, end in words],
    }


def _transcribe_mlx(segments, language="en"):
    module = MagicMock()
    module.transcribe.return_value = {"text": "ignored", "segments": segments}
    with (
        patch("vocal_analyzer.engine.transcription._is_macos_arm64", return_value=True),
        patch("vocal_analyzer.engine.transcription.module_installed", return_value=True),
        patch("vocal_analyzer.engine._whisper_mlx._require_mlx_whisper", return_value=module),
    ):
        result = transcribe_audio(Path("take.wav"), "small", backend="mlx", language=language)
    return result, module.transcribe.call_args.kwargs


def _words(result):
    return [(s.text, s.start, s.end) for s in result.segments]


def test_repetition_loop_segment_is_dropped():
    result, _ = _transcribe_mlx(
        [
            _segment([(" should", 15.5, 16.9), (" should", 16.9, 18.62)], cr=17.08),
            _segment([(" Moon.", 124.88, 126.28)], cr=1.13),
        ]
    )
    assert _words(result) == [("Moon.", 124.88, 126.28)]
    assert result.full_text == "Moon."


def test_silent_low_confidence_segment_is_dropped_and_confident_one_kept():
    result, _ = _transcribe_mlx(
        [
            _segment([(" Beep", 84.78, 85.2)], ns=0.75, lp=-1.4),
            _segment([(" mention,", 142.4, 143.0), (" machine,", 143.1, 143.9)], ns=0.88, lp=-0.4),
        ]
    )
    assert _words(result) == [("mention,", 142.4, 143.0), ("machine,", 143.1, 143.9)]


def test_words_without_a_letter_of_the_language_are_dropped():
    result, _ = _transcribe_mlx(
        [
            _segment(
                [
                    (" \u0294", 22.86, 23.1),  # LATIN LETTER GLOTTAL STOP, an IPA letter
                    (" \u10da\u10da\u10da\ufffd", 118.54, 119.94),  # Georgian, then a broken byte
                    (" \ufffd", 89.96, 90.0),
                    (" ?", 90.1, 90.2),
                    (" na\u00efve,", 125.0, 125.4),
                    (" 2026", 125.5, 126.0),
                    (" Mo\ufffdon", 126.1, 126.5),
                ]
            ),
        ]
    )
    assert _words(result) == [
        ("na\u00efve,", 125.0, 125.4),
        ("2026", 125.5, 126.0),
        ("Moon", 126.1, 126.5),
    ]


def test_cyrillic_words_are_kept_for_russian_and_dropped_for_english():
    segments = [_segment([(" \u0434\u0430", 1.0, 1.4)])]
    russian, _ = _transcribe_mlx(segments, language="ru")
    english, _ = _transcribe_mlx(segments, language="en")
    assert _words(russian) == [("\u0434\u0430", 1.0, 1.4)]
    assert _words(english) == []


def test_language_tag_reaches_whisper_as_its_primary_subtag():
    _, kwargs = _transcribe_mlx([], language="en-gb")
    assert kwargs["language"] == "en"
    assert kwargs["condition_on_previous_text"] is False
    _, kwargs = _transcribe_mlx([], language=None)
    assert kwargs["language"] is None


def _joins(words):
    return [(word.text, word.joins_previous) for word in words]


INITIALS = WhisperSegment(
    [
        WhisperWord(" My", 0.0, 0.2),
        WhisperWord(" dog,", 0.2, 0.5),
        WhisperWord(" P", 0.6, 0.8),
        WhisperWord(".D.,", 0.8, 1.2),
        WhisperWord(" was", 1.3, 1.5),
    ]
)


def test_a_word_whisper_wrote_without_a_leading_space_joins_the_word_before_it():
    assert _joins(kept_words([INITIALS], "en")) == [
        ("My", False),
        ("dog,", False),
        ("P", False),
        (".D.,", True),
        ("was", False),
    ]


def test_a_word_after_a_dropped_word_or_segment_does_not_join():
    dropped_word = WhisperSegment([WhisperWord(" \u0294", 0.0, 0.2), WhisperWord("ok", 0.2, 0.4)])
    loop = WhisperSegment([WhisperWord(" so", 1.0, 1.2)], compression_ratio=17.0)
    after_loop = WhisperSegment([WhisperWord("on", 1.2, 1.4)])
    assert _joins(kept_words([dropped_word, loop, after_loop], "en")) == [
        ("ok", False),
        ("on", False),
    ]


def test_no_word_joins_in_a_language_whisper_writes_without_spaces():
    words = WhisperSegment([WhisperWord("\u4f60", 0.0, 0.2), WhisperWord("\u597d", 0.2, 0.4)])
    assert _joins(kept_words([words], "zh")) == [("\u4f60", False), ("\u597d", False)]
    assert _joins(kept_words([words], None, "zh")) == [("\u4f60", False), ("\u597d", False)]


def test_mlx_keeps_a_continuing_word_and_reads_it_joined():
    result, _ = _transcribe_mlx(
        [
            _segment(
                [(" My", 0.0, 0.2), (" dog,", 0.2, 0.5), (" P", 0.6, 0.8), (".D.,", 0.8, 1.2)]
            ),
        ]
    )
    assert result.full_text == "My dog, P.D.,"
    assert result.to_dict()["segments"][2:] == [
        {"text": "P", "start": 0.6, "end": 0.8},
        {"text": ".D.,", "start": 0.8, "end": 1.2, "joins_previous": True},
    ]


@dataclass
class _FasterWord:
    start: float
    end: float
    word: str


@dataclass
class _FasterSegment:
    text: str
    words: list[_FasterWord]
    compression_ratio: float
    avg_logprob: float
    no_speech_prob: float


def test_faster_whisper_drops_the_same_output():
    segments = [
        _FasterSegment(
            " beep beep",
            [_FasterWord(91.6, 92.0, " beep"), _FasterWord(92.0, 92.4, " beep")],
            46.48,
            -0.16,
            0.61,
        ),
        _FasterSegment(
            " \u0294 Mean.",
            [_FasterWord(100.0, 100.2, " \u0294"), _FasterWord(127.84, 129.24, " Mean.")],
            1.1,
            -0.3,
            0.2,
        ),
    ]
    module = MagicMock()
    module.WhisperModel.return_value.transcribe.return_value = (iter(segments), MagicMock())
    with patch(
        "vocal_analyzer.engine._whisper_faster._require_faster_whisper",
        return_value=module,
    ):
        result = transcribe_audio(Path("take.wav"), "tiny", backend="faster-whisper")
    assert _words(result) == [("Mean.", 127.84, 129.24)]
    assert module.WhisperModel.return_value.transcribe.call_args.kwargs["language"] == "en"


def test_wordless_voiced_stretches_become_non_speech_spans():
    voiced = np.array([1.0, 1.5, 2.0, 2.5, 3.0, 5.0, 5.5, 6.0, 6.5, 7.0, 7.5, 10.0, 10.5])
    words = [TranscriptSegment("Moon", 6.0, 6.4)]
    # 1.0-3.0 has no word; 5.0-7.5 holds "Moon"; 10.0-10.5 is shorter than two seconds.
    assert find_non_speech_spans(voiced, words) == [NonSpeechSpan(1.0, 3.0)]
    assert find_non_speech_spans(voiced, []) == [NonSpeechSpan(1.0, 3.0), NonSpeechSpan(5.0, 7.5)]
    assert find_non_speech_spans(np.array([]), []) == []


def test_transcript_saved_before_non_speech_spans_loads_without_them():
    stored = {
        "full_text": "Moon",
        "segments": [{"text": "Moon", "start": 124.92, "end": 126.32}],
        "model_name": "small",
        "backend_name": "mlx",
        "vowel_formants": [],
    }
    transcript = TranscriptResult.from_dict(stored)
    assert transcript.non_speech_spans == []
    transcript.non_speech_spans = [NonSpeechSpan(30.42, 47.98)]
    assert TranscriptResult.from_dict(transcript.to_dict()).non_speech_spans == [
        NonSpeechSpan(30.42, 47.98)
    ]


def test_faster_whisper_keeps_a_continuing_word_and_reads_it_joined():
    segments = [
        _FasterSegment(
            " P.D.,", [_FasterWord(0.6, 0.8, " P"), _FasterWord(0.8, 1.2, ".D.,")], 1.1, -0.3, 0.2
        ),
    ]
    module = MagicMock()
    module.WhisperModel.return_value.transcribe.return_value = (iter(segments), MagicMock())
    _MODEL_CACHE.clear()
    with patch(
        "vocal_analyzer.engine._whisper_faster._require_faster_whisper",
        return_value=module,
    ):
        result = transcribe_audio(Path("take.wav"), "tiny", backend="faster-whisper")
    _MODEL_CACHE.clear()
    assert result.full_text == "P.D.,"
    assert _joins(result.segments) == [("P", False), (".D.,", True)]
