"""A session folder: the plan, an append-only event log and the raw sound.

``plan.json`` holds the cards. ``events.jsonl`` gains one line per event and is never
rewritten, so a crash or reload keeps everything before it. ``audio/<stream>.f32`` is mono
32-bit float PCM. One stream is one uninterrupted capture. A sample count in an event is a
position in its stream. ``live/<stream>-<version>.jsonl`` holds what each version of the app
computed while the speaker read.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from benchmarks.experiments.microphone_session.cards import Card, plan_json


@dataclass(frozen=True)
class Reading:
    """Where one card's last kept attempt lies."""

    card: Card
    stream: str
    start: int
    end: int
    attempts: int


@dataclass(frozen=True)
class Session:
    folder: Path

    @classmethod
    def create(cls, folder: Path, seed: int) -> Session:
        """Open ``folder``, writing a new plan only when it has none."""
        for name in ("audio", "live"):
            (folder / name).mkdir(parents=True, exist_ok=True)
        path = folder / "plan.json"
        if not path.exists():
            path.write_text(json.dumps(plan_json(seed), indent=1), encoding="utf-8")
        return cls(folder)

    @property
    def plan(self) -> dict[str, Any]:
        data: dict[str, Any] = json.loads((self.folder / "plan.json").read_text(encoding="utf-8"))
        return data

    def cards(self) -> list[Card]:
        return [Card(**card) for card in self.plan["cards"]]

    def append(self, event: dict[str, Any]) -> None:
        with (self.folder / "events.jsonl").open("a", encoding="utf-8") as log:
            log.write(json.dumps(event) + "\n")

    def events(self) -> Iterator[dict[str, Any]]:
        path = self.folder / "events.jsonl"
        if not path.exists():
            return
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                continue  # A crash can cut the last line short.

    def readings(self) -> dict[str, Reading]:
        """The last attempt of each card that was finished and not set aside."""
        cards = {card.card: card for card in self.cards()}
        kept: dict[str, Reading] = {}
        attempts = dict.fromkeys(cards, 0)
        started: dict[str, Any] | None = None
        for event in self.events():
            kind, card = event["type"], str(event.get("card"))
            if kind.startswith("reading_") and card not in cards:
                continue
            if kind == "reading_start":
                started = event
                attempts[card] += 1
                kept.pop(card, None)
            elif kind == "reading_end" and started and started["card"] == card:
                if event["stream"] == started["stream"] and event["sample"] > started["sample"]:
                    kept[card] = Reading(
                        cards[card],
                        event["stream"],
                        started["sample"],
                        event["sample"],
                        attempts[card],
                    )
                started = None
            elif kind == "reading_void":
                kept.pop(card, None)
                started = None
            elif kind == "stream_start":
                started = None
        return kept

    def streams(self) -> dict[str, dict[str, Any]]:
        return {
            event["stream"]: event for event in self.events() if event["type"] == "stream_start"
        }

    def audio(self, stream: str) -> np.ndarray:
        path = self.folder / "audio" / f"{stream}.f32"
        data = path.read_bytes() if path.exists() else b""
        return np.frombuffer(data[: len(data) // 4 * 4], dtype="<f4")
