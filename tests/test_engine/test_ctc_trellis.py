from collections.abc import Sequence

import numpy as np
import pytest

from vocal_analyzer.engine.ctc_trellis import ctc_viterbi, with_wildcard


def _log_probs(rows: list[list[float]]) -> np.ndarray:
    return np.log(np.asarray(rows))


def _plain_viterbi(log_probs: np.ndarray, tokens: Sequence[int], blank: int) -> np.ndarray:
    """The trellis as origin/main had it, one back-pointer row per frame: the oracle."""
    frames, length = log_probs.shape[0], len(tokens)
    states = 2 * length + 1
    extended = np.full(states, blank)
    extended[1::2] = tokens
    can_skip = np.zeros(states, dtype=bool)
    can_skip[3::2] = extended[3::2] != extended[1:-2:2]
    score = np.full(states, -np.inf)
    score[0] = log_probs[0, blank]
    score[1] = log_probs[0, extended[1]]
    back = np.zeros((frames, states), dtype=np.int8)
    for t in range(1, frames):
        step = np.concatenate(([-np.inf], score[:-1]))
        jump = np.where(can_skip, np.concatenate(([-np.inf, -np.inf], score[:-2])), -np.inf)
        candidates = np.stack([score, step, jump])
        back[t] = candidates.argmax(axis=0)
        score = candidates[back[t], np.arange(states)] + log_probs[t, extended]
    state = states - 1 if score[-1] >= score[-2] else states - 2
    if not np.isfinite(score[state]):
        raise ValueError(f"{frames} frames cannot hold {length} tokens")
    path = np.empty(frames, dtype=int)
    for t in range(frames - 1, -1, -1):
        path[t] = state
        state -= int(back[t, state])
    return np.where(path % 2 == 1, (path - 1) // 2, -1)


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


def test_a_checkpoint_spacing_of_k_frames_backtracks_the_k_frames_of_each_block() -> None:
    # Ten frames, token a on frames 2-3 and b on frames 6-8, the rest blank. Spacing 4 keeps
    # scores at frames 0, 4 and 8, so the last block holds only frame 9.
    rows = [[0.8, 0.1, 0.1]] * 10
    rows[2] = rows[3] = [0.1, 0.8, 0.1]
    rows[6] = rows[7] = rows[8] = [0.1, 0.1, 0.8]
    expected = [-1, -1, 0, 0, -1, -1, 1, 1, 1, -1]
    for every in (1, 2, 3, 4, 9, 10, 11):
        assert ctc_viterbi(_log_probs(rows), [1, 2], blank=0, every=every).tolist() == expected


@pytest.mark.parametrize("ties", [False, True], ids=["continuous", "ties"])
def test_the_checkpointed_trellis_gives_the_plain_trellis_path(ties: bool) -> None:
    # With ties, every posterior is 0.25 or 0.5, so many paths score the same and only the
    # tie-breaking order picks one.
    rng = np.random.default_rng(7)
    for _ in range(300):
        frames = int(rng.integers(1, 60))
        tokens = rng.integers(1, 4, size=int(rng.integers(1, max(2, frames // 2 + 2)))).tolist()
        if ties:
            log_probs = np.log(rng.choice([0.25, 0.5], size=(frames, 4)))
        else:
            log_probs = np.log(rng.dirichlet(np.ones(4), size=frames))
        try:
            expected = _plain_viterbi(log_probs, tokens, 0).tolist()
        except ValueError:
            with pytest.raises(ValueError):
                ctc_viterbi(log_probs, tokens, 0)
            continue
        for every in (None, 1, 2, 3, 5, 7, max(1, frames - 1), frames, frames + 1):
            assert ctc_viterbi(log_probs, tokens, 0, every=every).tolist() == expected
