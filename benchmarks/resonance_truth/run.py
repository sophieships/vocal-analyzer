"""Run the benchmark: ``python -m benchmarks.resonance_truth.run --output DIR``."""

from __future__ import annotations

import argparse
import logging
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np

from benchmarks.reporting import environment_metadata, git_metadata, now_utc, write_json
from benchmarks.resonance_truth.changes import (
    BASE,
    CHANGES,
    LENGTHS,
    PARTS,
    Change,
)
from benchmarks.resonance_truth.readings import PACKET_S, READINGS, live_traces, measure
from benchmarks.resonance_truth.report import render_markdown
from benchmarks.resonance_truth.score import PITCH_SLOPE_LIMITS, length_slope, summarize, true_step
from benchmarks.resonance_truth.voices import (
    CONTROLS,
    VOICES,
    Voice,
    expected_movement,
    render,
    render_control,
)

SETTLED_PACKETS = 100
HOLD_PACKETS = 50
DISPLAY_PACKETS = 150
DISPLAY_MIN = 5


def _measure(job: tuple[Voice, Change]) -> dict[str, Any]:
    logging.disable(logging.WARNING)
    voice, change = job
    return {"voice": voice.name, "method": voice.method, "change": change.name} | measure(
        *render(voice, change)
    )


def _measure_control(job: tuple[str, str, Change]) -> dict[str, Any]:
    logging.disable(logging.WARNING)
    kind, clip, change = job
    voice = f"{kind}, {Path(clip).stem}"
    return {"voice": voice, "change": change.name} | measure(
        *render_control(kind, clip, change.length)
    )


def _expected(job: tuple[Voice, Change]) -> dict[str, float]:
    return expected_movement(*job)


def displayed(trace: np.ndarray) -> np.ndarray:
    """The median of the last 3 s of voiced readings, which is what the gauge draws."""
    shown = np.full(len(trace), np.nan)
    for index in range(len(trace)):
        recent = trace[max(0, index + 1 - DISPLAY_PACKETS) : index + 1]
        recent = recent[np.isfinite(recent)]
        if len(recent) >= DISPLAY_MIN:
            shown[index] = np.median(recent)
    return shown


def reaction(voice: Voice) -> dict[str, Any]:
    """Seconds after the tract shortens until each displayed live reading shows half of it.

    The take plays twice, the second time with a 10% shorter tract. The control plays the
    unchanged take twice, so at each packet both hold the same words. Half is reached when the
    difference passes half of the true change and stays there for a second.
    """
    first, rate = render(voice)
    second, _ = render(voice, LENGTHS[0])
    changed = live_traces(np.concatenate([first, second]), rate)
    control = live_traces(np.concatenate([first, first]), rate)
    switch = round(len(first) / rate / PACKET_S)
    true = true_step(LENGTHS[0])
    low, high = PITCH_SLOPE_LIMITS
    result: dict[str, Any] = {"voice": voice.name}
    for name, trace in changed.items():
        smooth = (lambda values: values) if name == "live_scale" else displayed
        moved = 100.0 * np.log(smooth(trace) / smooth(control[name]))[switch:]
        moved = np.where(np.isfinite(moved), moved, -np.inf)
        settled = moved[-SETTLED_PACKETS:][np.isfinite(moved[-SETTLED_PACKETS:])]
        final = float(np.median(settled)) if len(settled) else None
        held = np.lib.stride_tricks.sliding_window_view(moved >= 0.5 * true, HOLD_PACKETS)
        reached = np.flatnonzero(held.all(axis=1))
        result[name] = {
            "final": final,
            "follows": bool(len(reached) and final is not None and low <= final / true <= high),
            "half_s": float((reached[0] + 1) * PACKET_S) if len(reached) else None,
        }
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    started = time.monotonic()
    jobs = [(voice, change) for voice in VOICES for change in CHANGES]
    with ProcessPoolExecutor(args.workers) as pool:
        reactions = pool.map(reaction, VOICES)
        parts = pool.map(_expected, [(voice, change) for change in PARTS for voice in VOICES])
        clips = [voice.clip for voice in VOICES if voice.clip]
        controls = pool.map(
            _measure_control,
            [
                (kind, clip, change)
                for kind in CONTROLS
                for clip in clips
                for change in (BASE, *LENGTHS)
            ],
        )
        rows = list(pool.map(_measure, jobs, chunksize=4))
        reaction_rows, control_rows, part_rows = list(reactions), list(controls), list(parts)
    table = {(row["voice"], row["change"]): row for row in rows}
    summary = summarize(table, [voice.name for voice in VOICES])
    expected = {
        change.name: {
            key: float(np.median([row[key] for row in part_rows[start : start + len(VOICES)]]))
            for key in part_rows[0]
        }
        for change, start in zip(PARTS, range(0, len(part_rows), len(VOICES)), strict=True)
    }
    control_table = {(row["voice"], row["change"]): row for row in control_rows}
    control_slopes = {
        voice: {name: length_slope(control_table, voice, name) for name in READINGS}
        for voice in dict.fromkeys(row["voice"] for row in control_rows)
    }
    payload = {
        "generated_at": now_utc().isoformat(),
        "git": git_metadata(),
        "environment": environment_metadata(),
        "seconds": round(time.monotonic() - started, 1),
        "summary": summary,
        "expected": expected,
        "reactions": reaction_rows,
        "controls": control_slopes,
        "rows": rows + control_rows,
    }
    args.output.mkdir(parents=True, exist_ok=True)
    write_json(args.output / "resonance-truth.json", payload)
    markdown = render_markdown(payload)
    (args.output / "resonance-truth.md").write_text(markdown, encoding="utf-8")
    print(markdown)


if __name__ == "__main__":
    main()
