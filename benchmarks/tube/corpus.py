"""The tube-truth corpus: static vowels on a grid, and sentences from synthetic speakers.

Static vowels cross tract length, shape and fundamental frequency. A synthetic speaker
is a tract length, a pitch level and a voice quality; every speaker says the same
sentences (sequences of vowel-like shapes with moving pitch), so differences between
speakers on one sentence come from the speaker and differences between sentences of
one speaker come from content.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

import numpy as np

from benchmarks.tube.render import HOP_S, Render, render
from benchmarks.tube.shapes import REFERENCE_LENGTH_CM, SHAPES, Shape, blend, tract
from benchmarks.tube.source import SourceSpec
from benchmarks.tube.tract import Tract

LENGTHS_CM = (12.5, 14.0, 15.5, 17.0, 18.5)
STATIC_F0_HZ = (90.0, 120.0, 160.0, 200.0, 250.0, 300.0, 350.0, 420.0, 500.0, 600.0)
STATIC_DURATION_S = 1.2

SPEAKER_F0_HZ = (110.0, 165.0, 220.0, 300.0)


@dataclass(frozen=True)
class Quality:
    """Source shape, aspiration level and glottal opening of one voice quality."""

    rd: float
    aspiration_db: float
    glottal_area_cm2: float


QUALITIES: dict[str, Quality] = {
    "modal": Quality(0.9, -30.0, 0.0),
    "breathy": Quality(2.0, -15.0, 0.03),
}
VOWEL_S = 0.25
STEADY_S = 0.14

# Shape names and pitch offsets in semitones, one pair per vowel.
SENTENCES: tuple[tuple[tuple[str, float], ...], ...] = (
    (
        ("schwa", 1.0),
        ("i", 2.0),
        ("a", 1.5),
        ("e", 0.5),
        ("o", 0.0),
        ("u", -0.5),
        ("a", -1.0),
        ("schwa", -2.0),
    ),
    (
        ("a", 0.5),
        ("e", 1.5),
        ("i", 3.0),
        ("schwa", 1.0),
        ("u", 0.5),
        ("o", -0.5),
        ("i", -1.0),
        ("e", -2.5),
    ),
    (
        ("o", 2.0),
        ("u", 1.0),
        ("schwa", 0.5),
        ("a", 2.5),
        ("i", 0.0),
        ("e", -0.5),
        ("o", -1.5),
        ("a", -3.0),
    ),
    (
        ("e", 0.0),
        ("a", 1.0),
        ("u", 2.0),
        ("o", 1.5),
        ("i", 1.0),
        ("schwa", -0.5),
        ("e", -1.5),
        ("u", -2.0),
    ),
)


def _seed(text: str) -> int:
    return int.from_bytes(hashlib.sha256(text.encode()).digest()[:4])


@dataclass(frozen=True)
class StaticVowel:
    """One sustained vowel."""

    entry_id: str
    shape: str
    length_cm: float
    f0_hz: float
    quality: str


@dataclass(frozen=True)
class Speaker:
    """One synthetic speaker."""

    speaker_id: str
    length_cm: float
    f0_hz: float
    quality: str

    @property
    def scale(self) -> float:
        """Frequency scale relative to the reference length; shorter tracts are above 1."""
        return REFERENCE_LENGTH_CM / self.length_cm


def static_vowels() -> tuple[StaticVowel, ...]:
    return tuple(
        StaticVowel(f"tube-{shape}-{length:g}cm-{f0:g}hz-{quality}", shape, length, f0, quality)
        for quality in QUALITIES
        for length in LENGTHS_CM
        for shape in SHAPES
        for f0 in STATIC_F0_HZ
    )


def speakers() -> tuple[Speaker, ...]:
    return tuple(
        Speaker(f"tube-spk-{length:g}cm-{f0:g}hz-{quality}", length, f0, quality)
        for quality in QUALITIES
        for length in LENGTHS_CM
        for f0 in SPEAKER_F0_HZ
    )


def _source(entry_id: str, quality: Quality) -> SourceSpec:
    return SourceSpec(
        rd=quality.rd,
        jitter_percent=0.5,
        shimmer_percent=2.0,
        aspiration_db=quality.aspiration_db,
        seed=_seed(entry_id),
    )


def render_static(item: StaticVowel, *, sample_rate_hz: int = 48_000) -> Render:
    quality = QUALITIES[item.quality]
    shape_tract = tract(
        SHAPES[item.shape], item.length_cm, glottal_area_cm2=quality.glottal_area_cm2
    )
    return render(
        lambda _time: shape_tract,
        lambda _time: item.f0_hz,
        _source(item.entry_id, quality),
        STATIC_DURATION_S,
        sample_rate_hz=sample_rate_hz,
    )


def _sentence_shape(sentence: tuple[tuple[str, float], ...], time_s: float) -> Shape:
    """The shape at ``time_s``: steady in each vowel's middle, blended between vowels."""
    position = time_s / VOWEL_S
    index = min(int(position), len(sentence) - 1)
    offset = (position - index) * VOWEL_S - VOWEL_S / 2.0
    current = SHAPES[sentence[index][0]]
    neighbour = index + (1 if offset > 0 else -1)
    if abs(offset) <= STEADY_S / 2.0 or not 0 <= neighbour < len(sentence):
        return current
    travel = (abs(offset) - STEADY_S / 2.0) / (VOWEL_S - STEADY_S)
    return blend(current, SHAPES[sentence[neighbour][0]], 0.5 - 0.5 * np.cos(np.pi * travel))


def _sentence_semitones(sentence: tuple[tuple[str, float], ...], time_s: float) -> float:
    centres = (np.arange(len(sentence)) + 0.5) * VOWEL_S
    return float(np.interp(time_s, centres, [offset for _, offset in sentence]))


def render_sentence(
    speaker: Speaker, sentence_index: int, *, sample_rate_hz: int = 48_000
) -> Render:
    sentence = SENTENCES[sentence_index]
    quality = QUALITIES[speaker.quality]
    tracts: dict[int, Tract] = {}

    def tract_at(time_s: float) -> Tract:
        frame = round(time_s / HOP_S)
        if frame not in tracts:
            tracts[frame] = tract(
                _sentence_shape(sentence, frame * HOP_S),
                speaker.length_cm,
                glottal_area_cm2=quality.glottal_area_cm2,
            )
        return tracts[frame]

    return render(
        tract_at,
        lambda time_s: speaker.f0_hz * 2.0 ** (_sentence_semitones(sentence, time_s) / 12.0),
        _source(f"{speaker.speaker_id}-s{sentence_index}", quality),
        len(sentence) * VOWEL_S,
        sample_rate_hz=sample_rate_hz,
    )
