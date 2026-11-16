# ruff: noqa: RUF001 (espeak phone symbols are IPA letters)
from pathlib import Path

import numpy as np
import pytest

from vocal_analyzer.engine import ctc_alignment, neural
from vocal_analyzer.engine.alignment import AlignmentRequest, AlignmentUnavailableError
from vocal_analyzer.engine.ctc_alignment import (
    CtcWav2Vec2AlignmentBackend,
    ctc_viterbi,
    espeak_symbol,
    expected_frames,
    frame_time,
    spans_from_frames,
    with_wildcard,
)
from vocal_analyzer.models.timeline import AlignedVowelSegment, PhoneSegment
from vocal_analyzer.models.transcription import TranscriptResult, TranscriptSegment


def _log_probs(rows: list[list[float]]) -> np.ndarray:
    return np.log(np.asarray(rows))


def _transcript(*words: str) -> TranscriptResult:
    return TranscriptResult(
        full_text=" ".join(words),
        segments=[TranscriptSegment(word, 0.0, 0.0) for word in words],
        model_name="test",
        vowel_formants=[],
    )


def test_viterbi_follows_the_most_likely_frames_of_each_token() -> None:
    # columns: blank, a, b
    log_probs = _log_probs(
        [
            [0.1, 0.8, 0.1],
            [0.8, 0.1, 0.1],
            [0.1, 0.1, 0.8],
            [0.1, 0.1, 0.8],
            [0.8, 0.1, 0.1],
        ]
    )
    assert ctc_viterbi(log_probs, [1, 2], blank=0).tolist() == [0, -1, 1, 1, -1]


def test_viterbi_puts_a_blank_between_a_repeated_token() -> None:
    log_probs = _log_probs([[0.1, 0.9], [0.1, 0.9], [0.1, 0.9]])
    assert ctc_viterbi(log_probs, [1, 1], blank=0).tolist() == [0, -1, 1]


def test_viterbi_backtracks_through_more_states_than_an_int8_holds() -> None:
    tokens = [1, 2] * 35
    log_probs = _log_probs([[0.05, 0.9, 0.05] if t == 1 else [0.05, 0.05, 0.9] for t in tokens])
    assert ctc_viterbi(log_probs, tokens, blank=0).tolist() == list(range(70))


def test_viterbi_refuses_more_tokens_than_frames_can_hold() -> None:
    with pytest.raises(ValueError):
        ctc_viterbi(_log_probs([[0.1, 0.9], [0.1, 0.9]]), [1, 1], blank=0)


def test_the_wildcard_emits_each_frames_best_non_blank_token() -> None:
    # columns: blank, a, b; the blank's 0.7 in the first frame is not the wildcard's.
    extended, wildcard = with_wildcard(_log_probs([[0.7, 0.2, 0.1], [0.1, 0.3, 0.6]]), blank=0)
    assert wildcard == 3
    assert np.exp(extended[:, wildcard]).round(6).tolist() == [0.2, 0.6]


def test_a_wildcard_token_takes_the_frames_between_two_known_words() -> None:
    # columns: blank, a, b. Frames 1 and 2 favour b, which neither known word contains here.
    log_probs = _log_probs(
        [
            [0.1, 0.8, 0.1],
            [0.1, 0.2, 0.7],
            [0.1, 0.2, 0.7],
            [0.1, 0.8, 0.1],
        ]
    )
    extended, wildcard = with_wildcard(log_probs, blank=0)
    assert ctc_viterbi(extended, [1, wildcard, 1], blank=0).tolist() == [0, 1, 1, 2]


def test_frame_k_is_the_20_ms_cell_centred_on_its_25_ms_window() -> None:
    # 10 s at 16 kHz: (160000 - 400) // 320 + 1 frames; frame 498 reads samples
    # 159360..159760, centred at 9.9725 s, so its cell is 9.9625..9.9825 s.
    assert expected_frames(160_000) == 499
    assert frame_time(0) == pytest.approx(0.0025)
    assert frame_time(498) == pytest.approx(9.9625)
    assert frame_time(499) == pytest.approx(9.9825)


def test_spans_split_blanks_inside_a_word_and_leave_pauses_between_words() -> None:
    # Frame units (0, 2), (2, 4), (5, 6); each f is at 2.5 ms + 20 ms * f.
    spans = spans_from_frames(np.array([0, -1, -1, 1, -1, 2]), [0, 0, 1], [False] * 3)
    assert spans == [(0.0025, 0.0425), (0.0425, 0.0825), (0.1025, 0.1225)]


def test_an_unknown_word_spans_the_time_between_the_phones_around_it() -> None:
    # Tokens: a known phone (frame 0), two unknown words (frames 2 and 5), a known phone
    # (frame 7). Frame units (0, 1), (1, 4), (4, 7), (7, 8): the first unknown word starts
    # where the phone before it ends, the two meet midway between frames 3 and 5, and the
    # second ends where the phone after it starts.
    spans = spans_from_frames(
        np.array([0, -1, 1, -1, -1, 2, -1, 3]), [0, 1, 2, 3], [False, True, True, False]
    )
    assert spans == [(0.0025, 0.0225), (0.0225, 0.0825), (0.0825, 0.1425), (0.1425, 0.1625)]


def test_an_unknown_word_at_either_end_stops_at_its_own_frames() -> None:
    # Frame units (1, 3), (3, 4), (4, 6): the pauses before frame 1 and after frame 5 stay out.
    spans = spans_from_frames(np.array([-1, 0, -1, 1, -1, 2, -1]), [0, 1, 2], [True, False, True])
    assert spans == [(0.0225, 0.0625), (0.0625, 0.0825), (0.0825, 0.1225)]


def test_unstressed_ah_and_er_map_to_reduced_vowels() -> None:
    assert [espeak_symbol(label) for label in ("AH0", "AH1", "ER0", "ER1", "IY0", "T")] == [
        "ə",
        "ʌ",
        "ɚ",
        "ɜː",
        "iː",
        "t",
    ]


def _ready_backend(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, log_probs: np.ndarray
) -> CtcWav2Vec2AlignmentBackend:
    """A backend whose model output is ``log_probs``, without onnxruntime or model files."""
    backend = CtcWav2Vec2AlignmentBackend(cache_dir=tmp_path)
    monkeypatch.setattr(backend, "unavailable_reason", lambda: None)
    # The samples a take of len(log_probs) frames has: 400 + 320 per further frame.
    samples = np.zeros(400 + 320 * (len(log_probs) - 1), dtype=np.float32)
    monkeypatch.setattr(backend, "load_samples", lambda path: samples)
    monkeypatch.setattr(backend, "log_probs", lambda window: log_probs)
    backend._vocab = {"<pad>": 0, "k": 1, "æ": 2, "t": 3}
    return backend


def test_a_word_outside_the_dictionary_takes_time_and_yields_no_phones(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # columns: blank, k, æ, t. "cat" takes frames 0-3, then a blank frame 4, the unknown
    # word's wildcard frames 5-6 (best non-blank 0.6 and 0.5), and a closing pause frame 7.
    # The unknown word runs from the end of "cat" to its own last frame. AE1's confidence is
    # the mean of its two posteriors, (0.8 + 0.6) / 2.
    log_probs = _log_probs(
        [
            [0.1, 0.8, 0.05, 0.05],
            [0.1, 0.05, 0.8, 0.05],
            [0.1, 0.05, 0.6, 0.25],
            [0.1, 0.05, 0.05, 0.8],
            [0.8, 0.1, 0.05, 0.05],
            [0.1, 0.6, 0.15, 0.15],
            [0.3, 0.1, 0.1, 0.5],
            [0.9, 0.05, 0.03, 0.02],
        ]
    )
    backend = _ready_backend(monkeypatch, tmp_path, log_probs)
    result = backend.align(
        AlignmentRequest(
            Path("take.wav"),
            _transcript("Cat", "Xyzzy"),
            "en",
            pronunciations=(("K", "AE1", "T"), ()),
        )
    )
    assert [(w.text, w.start, w.end) for w in result.word_segments] == [
        ("Cat", 0.0025, 0.0825),
        ("Xyzzy", 0.0825, 0.1425),
    ]
    assert list(result.phone_segments) == [
        PhoneSegment("K", 0.0025, 0.0225, "Cat", word_index=0, confidence=0.8),
        PhoneSegment("AE1", 0.0225, 0.0625, "Cat", word_index=0, confidence=0.7),
        PhoneSegment("T", 0.0625, 0.0825, "Cat", word_index=0, confidence=0.8),
    ]
    assert list(result.vowel_segments) == [
        AlignedVowelSegment(
            "AE1",
            0.0225,
            0.0625,
            "Cat",
            vowel_class="open",
            stress=1,
            word_index=0,
            confidence=0.7,
        )
    ]
    assert result.metadata["model_revision"] == "c69750f5043e5e1f8a71ab95dd3b98338c280c92"
    assert result.metadata["method_version"] == "2"


def test_without_onnxruntime_the_backend_is_unavailable_and_says_why(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(neural, "is_available", lambda: False)
    backend = CtcWav2Vec2AlignmentBackend(cache_dir=tmp_path)
    assert not backend.is_available()
    with pytest.raises(AlignmentUnavailableError, match="neural extra"):
        backend.align(AlignmentRequest(Path("take.wav"), _transcript("cat"), "en", (("K",),)))


def test_without_the_model_files_the_backend_names_the_missing_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(ctc_alignment.neural, "is_available", lambda: True)
    backend = CtcWav2Vec2AlignmentBackend(cache_dir=tmp_path)
    expected = tmp_path / "wav2vec2-lv-60-espeak-cv-ft-onnx" / "c69750f" / "model_int8.onnx"
    assert not backend.is_available()
    with pytest.raises(AlignmentUnavailableError, match=str(expected)):
        backend.align(AlignmentRequest(Path("take.wav"), _transcript("cat"), "en", (("K",),)))


def test_a_request_without_pronunciations_is_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    backend = _ready_backend(monkeypatch, tmp_path, _log_probs([[0.1, 0.7, 0.1, 0.1]]))
    with pytest.raises(AlignmentUnavailableError, match="pronunciation"):
        backend.align(AlignmentRequest(Path("take.wav"), _transcript("cat"), "en"))
