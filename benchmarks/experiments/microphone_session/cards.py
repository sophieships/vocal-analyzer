"""The forty cards of a session: what to read, how to read it, and in which order.

A pair is one passage read twice in a row, with one deliberate change or none. Eight
pairs change brightness. Three pairs each repeat, or change pitch, weight or breathiness.
Every block holds two brightness pairs and three others, and each kind of change comes
first about as often as second, so drift over the session cannot look like a change.
"""

from __future__ import annotations

import random
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

BLOCKS = 4
CONTRAST = "brightness"
CONTROLS = ("unchanged", "pitch", "weight", "breathiness")
PAIRS = {CONTRAST: 8, **dict.fromkeys(CONTROLS, 3)}

LEVEL_SENTENCE = "On most mornings I open the window, make some tea and read the news."

# (title, what to do) for the plain and the changed reading of each kind.
WAYS: dict[str, tuple[tuple[str, str], tuple[str, str]]] = {
    CONTRAST: (
        ("DARKER", "Darker, larger resonance. Keep the same pitch, loudness and weight."),
        ("BRIGHTER", "Brighter, smaller resonance. Keep the same pitch, loudness and weight."),
    ),
    "unchanged": (
        ("USUAL VOICE", "Your usual voice."),
        ("USUAL VOICE", "Your usual voice."),
    ),
    "pitch": (
        ("LOWER PITCH", "Lower pitch. Keep the same resonance and weight."),
        ("HIGHER PITCH", "Clearly higher pitch. Keep the same resonance and weight."),
    ),
    "weight": (
        ("LIGHTER", "Lighter, thinner voice. Keep the same pitch and resonance."),
        ("HEAVIER", "Heavier, fuller voice. Keep the same pitch and resonance."),
    ),
    "breathiness": (
        ("CLEAR", "Clear voice, no extra air. Keep the same pitch and resonance."),
        ("BREATHY", "Breathy voice, more air. Keep the same pitch and resonance."),
    ),
}

PASSAGES = tuple(Path(__file__).with_name("passages.txt").read_text(encoding="utf-8").splitlines())


@dataclass(frozen=True)
class Card:
    """One reading. ``changed`` marks the brighter, higher, heavier or breathier member."""

    card: str
    pair: str
    kind: str
    block: int
    changed: bool
    title: str
    instruction: str
    passage: str


def plan(seed: int) -> list[Card]:
    """Forty shuffled cards. The two readings of a pair always follow each other."""
    rng = random.Random(seed)
    passages = rng.sample(PASSAGES, len(PASSAGES))
    # Four blocks of three controls, never two of one kind: each kind skips one block.
    skipped = rng.sample(range(BLOCKS), BLOCKS)
    changed_first = {
        CONTRAST: [half for _ in range(BLOCKS) for half in rng.sample((True, False), 2)],
        **{
            kind: rng.sample((True, False, bool(index % 2)), 3)
            for index, kind in enumerate(rng.sample(CONTROLS, len(CONTROLS)))
        },
    }
    cards: list[Card] = []
    for block in range(BLOCKS):
        kinds = [CONTRAST, CONTRAST] + [
            kind for kind, skip in zip(CONTROLS, skipped, strict=True) if skip != block
        ]
        rng.shuffle(kinds)
        for kind in kinds:
            pair = f"p{len(cards) // 2 + 1:02d}"
            passage = passages.pop()
            first = changed_first[kind].pop()
            for changed in (first, not first):
                title, instruction = WAYS[kind][changed]
                card = f"r{len(cards) + 1:02d}"
                cards.append(
                    Card(card, pair, kind, block + 1, changed, title, instruction, passage)
                )
    return cards


def plan_json(seed: int) -> dict[str, Any]:
    return {"seed": seed, "level": LEVEL_SENTENCE, "cards": [asdict(card) for card in plan(seed)]}
