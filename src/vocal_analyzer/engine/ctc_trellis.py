"""The CTC Viterbi trellis of the phone aligner (``engine/ctc_alignment.py``).

The path is the torchaudio forced-alignment method written in NumPy: a blank between tokens,
and a blank skippable between two different tokens. A word without a pronunciation is one
wildcard token whose emission in each frame is that frame's highest non-blank log-probability.

The trellis runs over the whole take. Storing a back-pointer for every frame and state would
take frames x states bytes, which grows with the square of the take's length (15,483 frames x
6,077 states = 94 MB for a 310 s take, about 3.4 GB at 30 minutes). ``ctc_viterbi`` therefore
keeps the score vector only at every ``every``-th frame, then walks the blocks between those
checkpoints from the last to the first, recomputing each block's back-pointers from its
checkpoint. The recomputation repeats the forward pass's arithmetic, so the path is the one
the plain trellis gives, ties included, for about twice the trellis time.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np


def with_wildcard(log_probs: np.ndarray, blank: int) -> tuple[np.ndarray, int]:
    """``log_probs`` with one more column, each frame's highest non-blank log-probability.

    Returns the extended matrix and the wildcard column's index.
    """
    wildcard = np.delete(log_probs, blank, axis=1).max(axis=1, keepdims=True)
    return np.hstack([log_probs, wildcard]), log_probs.shape[1]


def checkpoint_spacing(frames: int) -> int:
    """Frames between score checkpoints: ``sqrt(8 * frames)``, which makes the checkpoints'
    float64 scores and one block's int8 back-pointers about equal in size."""
    return max(1, math.isqrt(8 * frames))


def ctc_viterbi(
    log_probs: np.ndarray, tokens: Sequence[int], blank: int, *, every: int | None = None
) -> np.ndarray:
    """Per frame, the index into ``tokens`` of the token the best CTC path emits; -1 is blank.

    ``every`` is the checkpoint spacing in frames (``checkpoint_spacing`` when omitted).
    """
    frames, length = log_probs.shape[0], len(tokens)
    states = 2 * length + 1
    extended = np.full(states, blank)
    extended[1::2] = tokens
    can_skip = np.zeros(states, dtype=bool)
    can_skip[3::2] = extended[3::2] != extended[1:-2:2]
    columns = np.arange(states)

    def advance(score: np.ndarray, t: int) -> tuple[np.ndarray, np.ndarray]:
        """Frame ``t``'s back-pointers (0 stay, 1 step, 2 skip) and scores from frame t - 1's."""
        step = np.concatenate(([-np.inf], score[:-1]))
        jump = np.where(can_skip, np.concatenate(([-np.inf, -np.inf], score[:-2])), -np.inf)
        candidates = np.stack([score, step, jump])
        back = candidates.argmax(axis=0).astype(np.int8)
        return back, candidates[back, columns] + log_probs[t, extended]

    every = every or checkpoint_spacing(frames)
    score = np.full(states, -np.inf)
    score[0] = log_probs[0, blank]
    score[1] = log_probs[0, extended[1]]
    checkpoints = [score]
    for t in range(1, frames):
        _, score = advance(score, t)
        if t % every == 0:
            checkpoints.append(score)
    state = states - 1 if score[-1] >= score[-2] else states - 2
    if not np.isfinite(score[state]):
        raise ValueError(f"{frames} frames cannot hold {length} tokens")
    path = np.empty(frames, dtype=int)
    # Block b recomputes the back-pointers of frames b * every + 1 to its last frame from the
    # checkpoint at frame b * every, then walks them backwards.
    for block in range(len(checkpoints) - 1, -1, -1):
        first = block * every
        last = min(first + every, frames - 1)
        back = np.zeros((last - first, states), dtype=np.int8)
        score = checkpoints[block]
        for t in range(first + 1, last + 1):
            back[t - first - 1], score = advance(score, t)
        for t in range(last, first, -1):
            path[t] = state
            state -= int(back[t - first - 1, state])
    path[0] = state
    return np.where(path % 2 == 1, (path - 1) // 2, -1)
