"""Directly rendered same-note trials with independent vowel timing.

The front third of the tube shortens by 20% in each asymmetric trial. Its
first three transfer poles all rise, by different fractions for each vowel.
Repeat trials keep the whole tube unchanged, including the glottal load.
Each repeat shares its source and timing with the corresponding changed trial.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace

import numpy as np

from benchmarks.contrast_replay import RATE, Pair
from benchmarks.tube.corpus import QUALITIES, _source
from benchmarks.tube.render import render
from benchmarks.tube.shapes import SHAPES, tract
from benchmarks.tube.source import SourceSpec
from benchmarks.tube.tract import Tract


def _shorten_front(tube: Tract) -> Tract:
    start = 2 * len(tube.lengths_cm) // 3
    lengths = tube.lengths_cm[:start] + tuple(x * 0.8 for x in tube.lengths_cm[start:])
    return replace(tube, lengths_cm=lengths)


def _hold(tube: Tract, hz: int, source: SourceSpec, duration: float, delay: float) -> np.ndarray:
    voice = render(lambda _: tube, lambda _: hz, source, duration, sample_rate_hz=RATE)
    return np.pad(voice.samples, (round(delay * RATE), 0))


def control_pairs(pitches: tuple[int, ...] = (140, 320)) -> Iterator[Pair]:
    """Yield four contrast pairs per vowel, tract length and nominal F0."""
    modal = QUALITIES["modal"]
    for vowel in "aiu":
        for cm, onset_a, onset_b in ((15.5, 0.0, 0.1), (17.0, 0.1, 0.0)):
            original = tract(SHAPES[vowel], cm)
            shorter = _shorten_front(original)
            glide = render(
                lambda _, tube=original: tube,
                lambda t: 130 + 45 * t / 1.2,
                _source(f"{vowel}-{cm}-glide", modal),
                1.2,
                sample_rate_hz=RATE,
            ).samples
            for hz in pitches:
                key = f"{vowel}-{cm}-{hz}"
                first = _hold(original, hz, _source(key + "-a", modal), 0.8, onset_a)
                source = _source(key + "-b", modal)
                # Halfway between the corpus sources in Rd and aspiration dB.
                breathy = replace(source, rd=1.45, aspiration_db=-22.5)
                for change, repeat, excitation in (
                    ("asymmetric", "repeat_timed", source),
                    ("asymmetric_breathy", "repeat_breathy", breathy),
                ):
                    for name, tube in ((change, shorter), (repeat, original)):
                        second = _hold(tube, hz, excitation, 0.94, onset_b)
                        yield Pair(f"{name}_{hz}hz", vowel, glide, first, second)
