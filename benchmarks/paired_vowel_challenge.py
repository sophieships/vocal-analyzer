"""Isolate pulse shape, aspiration, contour and geometry in the high /u/ replay."""

from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from itertools import product

import numpy as np

from benchmarks.contrast_controls import _shorten_front
from benchmarks.contrast_replay import RATE
from benchmarks.paired_vowels import score_pair, session
from benchmarks.tube.corpus import QUALITIES, _source
from benchmarks.tube.render import render
from benchmarks.tube.shapes import SHAPES, tract
from benchmarks.tube.source import SourceSpec
from benchmarks.tube.tract import Tract

TIMINGS = ((0.78, 0.16), (0.96, 0.02))
CONTOURS = {"same": (0.12, 5.2, 0.2), "alternate": (0.16, 6.1, 1.8)}


def hold(
    tube: Tract, source: SourceSpec, hz: int, offset: float, slot: int, contour: str
) -> tuple[np.ndarray, np.ndarray]:
    """Pad each hold to 1.12 seconds and return its first three transfer poles."""
    duration, onset = TIMINGS[slot]
    depth, speed, phase = CONTOURS[contour]

    def pitch(t: float) -> float:
        semitones = offset + depth * math.sin(math.tau * speed * t + phase)
        return hz * 2 ** (semitones / 12)

    voice = render(lambda _: tube, pitch, source, duration, sample_rate_hz=RATE)
    poles = np.array([r.frequency_hz for r in voice.frame_resonances[0][:3]])
    start = round(onset * RATE)
    padded = np.pad(voice.samples, (start, round(1.12 * RATE) - start - len(voice.samples)))
    return padded, poles


def challenge(hz: int) -> dict[str, dict[str, Counter[str]]]:
    tube = tract(SHAPES["u"], 15.5)
    shapes = {"unchanged": tube, "front": _shorten_front(tube)}
    modal, breathy = QUALITIES["modal"], QUALITIES["breathy"]
    totals: dict[str, dict[str, Counter[str]]] = {}
    with session(RATE, 9) as replay:
        for slot, seed in product(range(2), range(12)):
            key = f"oo-followup-{hz}-{slot}-{seed}"
            a, reference = hold(tube, _source(key + "-a", modal), hz, 0.0, slot, "same")
            source = _source(key + "-b", modal)
            for pulse, air, contour, offset, geometry in product(
                (modal.rd, breathy.rd),
                (modal.aspiration_db, breathy.aspiration_db),
                CONTOURS,
                (0.0, 0.6),
                shapes,
            ):
                excitation = replace(source, rd=pulse, aspiration_db=air)
                b, poles = hold(shapes[geometry], excitation, hz, offset, 1 - slot, contour)
                changed = geometry == "front"
                valid = np.all(poles > reference) if changed else np.array_equal(poles, reference)
                if len(poles) != 3 or not valid:
                    raise ValueError("Tube resonances disagree with the assigned condition")
                label = f"{geometry}/rd{pulse}/air{air}/{contour}/{offset:+.1f}"
                group = totals.setdefault(label, defaultdict(Counter))
                forward, reverse = replay(a, b), replay(b, a)
                score_pair(group, forward, reverse, changed)
                for trial in (forward, reverse):
                    group["timing"]["updates"] += len(trial["updates"])
                    group["timing"]["late"] += sum(
                        row["delay_us"] > 20_000 for row in trial["updates"]
                    )
    return totals


if __name__ == "__main__":
    pitches = (300, 320, 340)
    with ProcessPoolExecutor(max_workers=len(pitches)) as pool:
        results = dict(zip(pitches, pool.map(challenge, pitches), strict=True))
    print(json.dumps(results, indent=2, sort_keys=True))
