"""Where the CTC phone aligner cuts a long take into windows (#1530).

The model's attention grows with the square of its frame count: measured, an utterance of
29.5 s or less peaked at 1.3 to 1.7 GB resident memory, a 120 s input at 4.54 GB, and a 300 s
input passed 12 GB. ``CtcWav2Vec2AlignmentBackend`` therefore reads a take longer than
``WINDOW_LIMIT_S`` in windows of at most that length, each with the words that belong to it,
and a take that fits in one window in one call over the whole take.

The cuts come from the transcript's word times, which are the speech recogniser's and
imprecise. A window ends between two consecutive words, at the longest gap whose cut lies in
the later half of the window (in the whole window when the later half has none):

- a gap of ``PAUSE_LIMIT_S`` or more is a pause: the cut is the gap's midpoint, and neither
  window reads more than ``EDGE_PAD_S`` of the gap, so a long stretch without words is not read;
- a shorter gap is a word boundary that may be off: both windows read ``EDGE_PAD_S`` past the
  boundary, and each padded edge gets a filler token that takes the neighbouring speech, so a
  word whose recognised boundary is off by less than the pad still lies whole in its window.

The filler's emission in each frame is that frame's highest log-probability of any token,
blank included, less ``FILLER_PENALTY``. It can therefore hold all the neighbouring speech in
the pad at almost no cost, so the trellis gains nothing by sliding the window's own words onto
it, and it never ties a phone on frames where that phone is the most likely token. The
backend's wildcard for a word without a pronunciation (each frame's best non-blank token) is
costly on blank frames, so one such token holds only one stretch of speech; on hand-built
emissions where the pad held whole words with this window's phones, the trellis then moved
the first word of the window onto them.

A word that leaves no cut inside one window (it is longer than about the limit minus the pad)
is not aligned and is listed in ``WindowPlan.too_long``. Window starts lie on the model's frame
grid (``grid_s``), so every window's frames fall on the frames of the whole take.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

WINDOW_LIMIT_S: Final = 30.0
PAUSE_LIMIT_S: Final = 0.3
EDGE_PAD_S: Final = 0.5
FILLER_PENALTY: Final = float(np.log(1 / 0.99))


@dataclass(frozen=True)
class Window:
    """Audio from ``start_s`` to ``end_s`` aligned with words ``first_word`` to ``stop_word - 1``.

    ``lead_filler`` and ``trail_filler`` mark a padded edge at a word boundary.
    """

    start_s: float
    end_s: float
    first_word: int
    stop_word: int
    lead_filler: bool = False
    trail_filler: bool = False


@dataclass(frozen=True)
class WindowPlan:
    windows: tuple[Window, ...]
    too_long: tuple[int, ...] = ()


@dataclass(frozen=True)
class _Cut:
    after_word: int
    end_s: float
    next_start_s: float
    padded: bool


def plan_windows(
    duration_s: float,
    words: Sequence[tuple[float, float]],
    *,
    grid_s: float,
    limit_s: float = WINDOW_LIMIT_S,
    pause_s: float = PAUSE_LIMIT_S,
    pad_s: float = EDGE_PAD_S,
) -> WindowPlan:
    """Windows over a take of ``duration_s`` whose words have the (start, end) times ``words``."""
    if duration_s <= limit_s:
        return WindowPlan((Window(0.0, duration_s, 0, len(words)),))

    def snap(seconds: float) -> float:
        return max(0.0, math.floor(round(seconds / grid_s, 6)) * grid_s)

    windows: list[Window] = []
    too_long: list[int] = []
    first, start, lead = 0, snap(words[0][0] - pad_s), False
    while first < len(words):
        if duration_s - start <= limit_s or words[-1][1] + pad_s <= start + limit_s:
            end = duration_s if duration_s - start <= limit_s else words[-1][1] + pad_s
            windows.append(Window(start, end, first, len(words), lead))
            break
        cut = _best_cut(words, first, start, limit_s=limit_s, pause_s=pause_s, pad_s=pad_s)
        if cut is None:
            too_long.append(first)
            if first + 1 == len(words):
                break
            after = _cut_after(words, first, pause_s=pause_s, pad_s=pad_s)
            first, start, lead = first + 1, snap(after.next_start_s), after.padded
            continue
        windows.append(Window(start, cut.end_s, first, cut.after_word + 1, lead, cut.padded))
        first, start, lead = cut.after_word + 1, snap(cut.next_start_s), cut.padded
    return WindowPlan(tuple(windows), tuple(too_long))


def _cut_after(
    words: Sequence[tuple[float, float]], word: int, *, pause_s: float, pad_s: float
) -> _Cut:
    """The cut between ``word`` and the next word: a pause cut or a padded boundary cut."""
    end, following = words[word][1], words[word + 1][0]
    middle = (end + following) / 2
    if following - end >= pause_s:
        return _Cut(word, min(middle, end + pad_s), max(middle, following - pad_s), padded=False)
    return _Cut(word, middle + pad_s, middle - pad_s, padded=True)


def _best_cut(
    words: Sequence[tuple[float, float]],
    first: int,
    start: float,
    *,
    limit_s: float,
    pause_s: float,
    pad_s: float,
) -> _Cut | None:
    """The cut after the longest gap that keeps the window within the limit, later half first."""
    fitting = []
    for k in range(first, len(words) - 1):
        if words[k][1] > start + limit_s:
            break
        cut = _cut_after(words, k, pause_s=pause_s, pad_s=pad_s)
        if cut.end_s <= start + limit_s:
            fitting.append(cut)
    later = [c for c in fitting if (c.end_s + c.next_start_s) / 2 >= start + limit_s / 2]

    def gap(cut: _Cut) -> tuple[float, int]:
        # Rounded to 1 ms so float noise in the word times does not pick between equal gaps.
        return round(words[cut.after_word + 1][0] - words[cut.after_word][1], 3), cut.after_word

    return max(later or fitting, key=gap, default=None)


def with_edge_filler(emissions: np.ndarray, log_probs: np.ndarray) -> tuple[np.ndarray, int]:
    """``emissions`` with one more column: each frame's best ``log_probs`` less the penalty.

    Returns the extended matrix and the filler column's index.
    """
    filler = log_probs.max(axis=1, keepdims=True) - FILLER_PENALTY
    return np.hstack([emissions, filler]), emissions.shape[1]
