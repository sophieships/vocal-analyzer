"""Replay two vowels through the native fixed-lag comparison.

Run `make bench-paired-vowels` for synthetic controls in both playback orders.
The 600 ms and final shifts can include earlier matches. A cue needs two new
matches in a row, each delivered within one 20 ms packet of its deadline.
"""

from __future__ import annotations

import json
import math
import struct
import subprocess
from collections import Counter, defaultdict
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from itertools import chain
from typing import Any

import numpy as np

from benchmarks import contrast_replay as cr
from benchmarks.contrast_controls import control_pairs

Replay = Callable[[np.ndarray, np.ndarray], dict[str, Any]]


@contextmanager
def session(rate: int, history: int) -> Iterator[Replay]:
    """Reuse the process and FFT plans across trials, with new pitch and vowel state per hold."""
    program = cr.EXAMPLES / "paired_vowels"
    with subprocess.Popen(
        [program, str(rate), str(history)], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as process:
        source, result = process.stdin, process.stdout
        assert source is not None and result is not None

        def replay(a: np.ndarray, b: np.ndarray) -> dict[str, Any]:
            if a.ndim != 1 or b.ndim != 1:
                raise ValueError("Expected two mono recordings")
            if max(len(a), len(b)) > 30 * rate:
                raise ValueError("A paired vowel hold can last at most 30 seconds")
            source.write(struct.pack("<II", len(a), len(b)))
            for pcm in (a, b):
                source.write(np.ascontiguousarray(pcm, dtype="<f8").tobytes())
            source.flush()
            reply = result.readline()
            if not reply:
                raise RuntimeError("Paired vowel replay stopped before returning its result")
            trial = json.loads(reply)
            hop = rate // 50
            _native_delays(trial, math.ceil(len(a) / hop))
            return trial

        yield replay
        source.close()
        if process.wait():
            raise RuntimeError("Paired vowel replay failed")


def _native_delays(trial: dict[str, Any], first_packets: int) -> None:
    """Model 20 ms arrivals with measured compute costs, excluding transport and rendering."""
    pending = 0
    updates = {row["ms"]: row for row in trial["updates"]}
    for index, elapsed in enumerate(trial["hop_us"], 1):
        pending = max(0, pending - 20_000) + elapsed
        if index == first_packets:
            pending += trial["finish_us"][0]
        ms = (index - first_packets) * 20
        if ms in updates:
            updates[ms]["delay_us"] = pending


def direction(shift: float | None) -> int | None:
    if shift is None:
        return None
    if abs(math.expm1(shift)) <= 0.03:
        return 0
    return 1 if shift > 0 else -1


def confirmation(updates: list[dict[str, Any]]) -> dict[str, Any] | None:
    previous = None
    for row in updates:
        cue = direction(row["log_shift"]) if row["fresh"] and row["delay_us"] <= 20_000 else None
        if cue and previous == (row["ms"] - 100, cue):
            return row
        previous = (row["ms"], cue)
    return None


def score_readings(
    group: Counter[str], forward: float | None, reverse: float | None, changed: bool | None
) -> None:
    """Score both log shifts. Natural performances have no known direction."""
    label = "movement" if changed is None else "false_cue"
    cues = direction(forward), direction(reverse)
    for order, shift, cue, sign in zip(
        ("forward", "reverse"), (forward, reverse), cues, (1, -1), strict=True
    ):
        group[f"{order}_missing"] += int(shift is None)
        group[f"{order}_answered"] += int(shift is not None)
        if changed:
            group[f"{order}_correct_sign"] += int(shift is not None and shift * sign > 0)
            group[f"{order}_correct_direction"] += int(cue == sign)
            group[f"{order}_wrong_direction"] += int(cue == -sign)
        else:
            group[f"{order}_{label}"] += int(bool(cue))
    group["pairs"] += 1
    group["pairs_missing_either"] += int(None in cues)
    if changed:
        group["pairs_correct"] += int(cues == (1, -1))
        group["pairs_wrong_either"] += int(cues[0] == -1 or cues[1] == 1)
    else:
        group[f"pairs_{label}"] += int(any(cues))


def score_pair(
    groups: dict[str, Counter[str]],
    forward: dict[str, Any],
    reverse: dict[str, Any],
    changed: bool | None,
) -> None:
    """An error and a withheld result in opposite orders both count against the same pair."""
    readings = []
    for order, trial in (("forward", forward), ("reverse", reverse)):
        updates = trial["updates"]
        raw = next((row for row in updates if row["ms"] == 600), None)
        live = confirmation(updates)
        final = trial["final"]
        readings.append([row["log_shift"] if row else None for row in (raw, live, final)])
        if live:
            end = direction(final["log_shift"])
            if not end:
                groups["confirmed"][f"{order}_lost_at_end"] += 1
            elif end != direction(live["log_shift"]):
                groups["confirmed"][f"{order}_reversed_at_end"] += 1

    for stage, a, b in zip(("600ms", "confirmed", "final"), *readings, strict=True):
        score_readings(groups[stage], a, b, changed)


def controls() -> dict[str, dict[str, Counter[str]]]:
    totals: dict[str, dict[str, Counter[str]]] = defaultdict(lambda: defaultdict(Counter))
    with session(cr.RATE, 9) as measure:
        for pair in chain(cr._tube_pairs(cr.PITCHES), control_pairs()):
            forward = measure(pair.first, pair.second)
            reverse = measure(pair.second, pair.first)
            changed = pair.condition.startswith(("shorter", "asymmetric"))
            score_pair(totals[f"{pair.condition}/{pair.vowel}"], forward, reverse, changed)
    return totals


if __name__ == "__main__":
    print(json.dumps(controls(), sort_keys=True, indent=2))
