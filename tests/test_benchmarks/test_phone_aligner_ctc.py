# ruff: noqa: RUF001 (espeak phone symbols are IPA letters)
import numpy as np
import pytest

from benchmarks.phone_aligner.ctc import ctc_viterbi, espeak_symbol, spans_from_frames


def _log_probs(rows: list[list[float]]) -> np.ndarray:
    return np.log(np.asarray(rows))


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


def test_spans_split_blanks_inside_a_word_and_leave_pauses_between_words() -> None:
    spans = spans_from_frames(np.array([0, -1, -1, 1, -1, 2]), [0, 0, 1], 0.02)
    assert spans == [(0.0, 0.04), (0.04, 0.08), (0.1, 0.12)]


def test_unstressed_ah_and_er_map_to_reduced_vowels() -> None:
    assert [espeak_symbol(label) for label in ("AH0", "AH1", "ER0", "ER1", "IY0", "T")] == [
        "ə",
        "ʌ",
        "ɚ",
        "ɜː",
        "iː",
        "t",
    ]
