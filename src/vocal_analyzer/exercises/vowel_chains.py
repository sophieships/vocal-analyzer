"""Vowel chains for the Resonance Target exercise, as sequences of the segment model.

Each chain keeps one vowel through five steps, from its target word to a short
sentence, so a resonance found on one word can be carried into speech a step at
a time. A chain is a sequence with id ``chain-<vowel>-<n>`` (n is 1-based), the
vowel as its title, ``manual`` advance on every segment and ``end='stop'``. The
first step is the target word; every later step contains it. The chains are
display content: Resonance Target stays unscored and sets no per-vowel target.

The vowels follow General American English. The ah chains avoid an r after the
vowel, because r lowers F3 and the live reading is (F3 - F1) / 2.
"""

from __future__ import annotations

import re
from typing import Final

from vocal_analyzer.exercises.segments import Segment, SegmentSequence

CHAIN_STEPS: Final[int] = 5
CHAIN_INSTRUCTION: Final[str] = "Chant it on one note first, then say it naturally."
_VOWEL = re.compile(r"[a-z]{1,16}")


def vowel_chain(
    vowel: str, description: str, index: int, steps: tuple[str, ...]
) -> SegmentSequence:
    """One chain as a sequence; ValueError unless its five steps keep the target word."""
    if not _VOWEL.fullmatch(vowel):
        raise ValueError("vowel must be 1-16 lower-case letters")
    if not 1 <= index <= 9:
        raise ValueError("chain index must be between 1 and 9")
    if len(steps) != CHAIN_STEPS:
        raise ValueError(f"a chain must have {CHAIN_STEPS} steps")
    target = steps[0].lower()
    if any(target not in step.lower() for step in steps):
        raise ValueError("every step must contain the chain's target word")
    return SegmentSequence(
        id=f"chain-{vowel}-{index}",
        title=vowel,
        description=description,
        group=f"chain-{vowel}",
        end="stop",
        start="first",
        segments=tuple(
            Segment(id=f"{vowel}-{index}-{step}", text=text, instruction=CHAIN_INSTRUCTION)
            for step, text in enumerate(steps, start=1)
        ),
    )


# vowel: (description, chains); a chain's steps are separated by " / ".
_CONTENT: Final[dict[str, tuple[str, tuple[str, str]]]] = {
    "ee": (
        "as in see",
        (
            "see / see three / see three trees / we see three green trees"
            " / we see three green trees each evening",
            "keep / keep sweet / keep sweet peas / Jean keeps sweet peas"
            " / Jean keeps sweet peas each week",
        ),
    ),
    "eh": (
        "as in bed",
        (
            "bed / red bed / ten red beds / Ben sent ten red beds"
            " / Ben sent ten red beds, then left",
            "fed / fed Jen / fed Jen eggs / Fred fed Jen eggs"
            " / Fred fed Jen eggs, then fresh bread",
        ),
    ),
    "ay": (
        "as in day",
        (
            "rain / gray rain / gray rain came / gray rain came today"
            " / gray rain came late today, they say",
            "name / same name / same name today / Jane gave the same name today"
            " / Jane gave the same name eight days straight",
        ),
    ),
    "ah": (
        "as in father, in General American English; no r follows the vowel,"
        " because r moves the reading",
        (
            "hot / hot pot / Tom's hot pot / Tom got a hot pot / Tom got a hot pot on top",
            "spa / calm spa / Mom's calm spa / Bob got a calm spa job"
            " / Bob got a calm spa job like Mom's",
        ),
    ),
    "oh": (
        "as in go",
        (
            "go / go home / go home slowly / Joe goes home slowly / Joe goes home slowly over snow",
            "boat / old boat / old gold boat / Rose rows an old gold boat"
            " / Rose rows an old gold boat alone",
        ),
    ),
    "oo": (
        "as in too",
        (
            "moon / blue moon / two blue moons / Sue drew two blue moons"
            " / Sue drew two blue moons in June",
            "soup / cool soup / cool soup at noon / Lou's cool soup at noon"
            " / Lou spoons cool soup at noon, too",
        ),
    ),
}

VOWEL_CHAINS: Final[tuple[SegmentSequence, ...]] = tuple(
    vowel_chain(vowel, description, index, tuple(chain.split(" / ")))
    for vowel, (description, chains) in _CONTENT.items()
    for index, chain in enumerate(chains, start=1)
)
