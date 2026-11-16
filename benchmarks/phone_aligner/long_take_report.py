"""Scoring and report of the ``--long-takes`` mode (``long_takes.py``).

Scoring pairs every vowel of the chunked run with the same vowel (word, position in word) of
the per-utterance run, for all vowels and for vowels whose per-utterance midpoint is within
``JOIN_DISTANCE_S`` of a frame where the joined emission matrix changes calls. Differences are
counted in tenths of a millisecond, rounded, so a difference of exactly 20 ms is within 20 ms
and two intervals that only touch do not overlap.
"""

from __future__ import annotations

import json
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np

from benchmarks.reporting import git_metadata, write_json
from vocal_analyzer.engine.ctc_alignment import (
    CHUNK_FRAMES,
    SAMPLE_RATE,
    chunk_starts,
    expected_frames,
    frame_time,
)
from vocal_analyzer.engine.pronunciation import is_vowel

JOIN_DISTANCE_S = 1.0
TAKES_FILE = "long-takes.json"


def vowels(phones: list[list[Any]]) -> dict[tuple[int, int], tuple[float, float]]:
    """Each vowel's (start, end), keyed by (word index, position among the word's vowels)."""
    keyed: dict[tuple[int, int], tuple[float, float]] = {}
    seen: dict[int, int] = {}
    for label, start, end, word in phones:
        if is_vowel(label):
            position = seen.get(word, 0)
            seen[word] = position + 1
            keyed[(word, position)] = (start, end)
    return keyed


def tenths_ms(a: float, b: float) -> int:
    """``|a - b|`` in tenths of a millisecond, rounded; the times have four decimals."""
    return round(abs(a - b) * 10_000)


def overlap(a: tuple[float, float], b: tuple[float, float]) -> bool:
    """Whether two (start, end) intervals share time; intervals that only touch do not."""
    return round(min(a[1], b[1]) * 10_000) > round(max(a[0], b[0]) * 10_000)


def summary(differences: list[int]) -> dict[str, float | None]:
    """Median, 90th percentile (ms) and share within 20 ms of differences in tenths of a ms."""
    if not differences:
        return {"median_ms": None, "p90_ms": None, "within_20ms": None}
    values = np.asarray(differences)
    return {
        "median_ms": round(float(np.median(values)) / 10, 1),
        "p90_ms": round(float(np.percentile(values, 90)) / 10, 1),
        "within_20ms": round(float((values <= 200).mean()), 4),
    }


def score_take(out_dir: Path, take_index: int, take: dict[str, Any]) -> dict[str, Any]:
    """Chunked against per-utterance vowels, for all vowels and those near a join."""
    baseline_run = json.loads((out_dir / f"take{take_index}-per-utterance.json").read_text())
    run = json.loads((out_dir / f"take{take_index}-chunked.json").read_text())
    starts = chunk_starts(expected_frames(round(take["duration_s"] * SAMPLE_RATE)))
    joins = [frame_time((a + CHUNK_FRAMES + b) // 2) for a, b in pairwise(starts)]
    words = [w for part in take["parts"] for w in part["words"]]
    baseline, chunked = vowels(baseline_run["phones"]), vowels(run["phones"])
    groups: dict[str, dict[str, Any]] = {
        name: {"vowels": 0, "missing": 0, "onset": [], "offset": [], "no_overlap": []}
        for name in ("all", "near_join")
    }
    for key, (start, end) in baseline.items():
        nearest = min((abs((start + end) / 2 - j) for j in joins), default=float("inf"))
        names = ["all"] + (["near_join"] if nearest <= JOIN_DISTANCE_S else [])
        for name in names:
            group = groups[name]
            group["vowels"] += 1
            if key not in chunked:
                group["missing"] += 1
                continue
            c_start, c_end = chunked[key]
            group["onset"].append(tenths_ms(c_start, start))
            group["offset"].append(tenths_ms(c_end, end))
            if not overlap((start, end), (c_start, c_end)):
                group["no_overlap"].append(
                    {
                        "word_index": key[0],
                        "word": words[key[0]],
                        "per_utterance": [start, end],
                        "chunked": [c_start, c_end],
                        "nearest_join_s": round(nearest, 2),
                    }
                )
    return {
        "speakers": take["speakers"],
        "duration_s": round(take["duration_s"], 2),
        "utterances": len(take["parts"]),
        "joins": len(joins),
        "runs": {
            mode: _resources(r) for mode, r in (("per-utterance", baseline_run), ("chunked", run))
        },
        **{
            name: {
                "vowels": g["vowels"],
                "missing": g["missing"],
                "no_overlap": g["no_overlap"],
                "onset": summary(g["onset"]),
                "offset": summary(g["offset"]),
            }
            for name, g in groups.items()
        },
    }


def _resources(run: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in run.items() if key != "phones"}


def _pct(value: float | None) -> str:
    return "-" if value is None else f"{100 * value:.1f} %"


def render(report: dict[str, Any]) -> str:
    lines = ["# CTC chunked model calls on long takes (#1530)", ""]
    lines += [
        "| Take | Vowels | Onset median / p90 / within 20 ms "
        "| Offset median / p90 / within 20 ms | Missing | No overlap |",
        "| --- | ---: | --- | --- | ---: | ---: |",
    ]
    for take in report["accuracy"]:
        for name in ("all", "near_join"):
            g = take[name]
            on, off = g["onset"], g["offset"]
            lines.append(
                f"| {take['duration_s']} s, {name.replace('_', ' ')} | {g['vowels']} "
                f"| {on['median_ms']} / {on['p90_ms']} ms / {_pct(on['within_20ms'])} "
                f"| {off['median_ms']} / {off['p90_ms']} ms / {_pct(off['within_20ms'])} "
                f"| {g['missing']} | {len(g['no_overlap'])} |"
            )
    lines += ["", "| Take | Run | Model calls | Wall | Model | Trellis | Peak RSS |"]
    lines += ["| --- | --- | ---: | ---: | ---: | ---: | ---: |"]
    for take in report["accuracy"] + report["resources"]:
        for mode, run in take["runs"].items():
            lines.append(
                f"| {take['duration_s']} s | {mode} | {run['model_calls']} | {run['seconds']} s "
                f"| {run['model_seconds']} s | {run['trellis_seconds']} s "
                f"| {run['peak_rss_bytes'] / 1e6:,.0f} MB |"
            )
    for index, study in report["margin"].items():
        lines += [
            "",
            f"Margin, take {index}: {study['calls']} calls every {study['step_frames']} frames",
            "",
        ]
        lines += [
            "| Frames from an inner edge | Pairs | Most likely token differs |",
            "| --- | ---: | ---: |",
        ]
        for b in study["bins"]:
            span = (
                f"{b['from_frames']}-{b['to_frames']}"
                if b["to_frames"] is not None
                else f"{b['from_frames']}+"
            )
            lines.append(f"| {span} | {b['pairs']} | {_pct(b['differs'])} |")
    return "\n".join(lines) + "\n"


def report(out_dir: Path, variant: str, threads: int | None) -> Path:
    takes = json.loads((out_dir / TAKES_FILE).read_text())["takes"]
    accuracy = [i for i, t in enumerate(takes) if t["kind"] == "accuracy"]
    result = {
        "git": git_metadata(),
        "ctc_variant": variant,
        "threads": threads,
        "accuracy": [score_take(out_dir, i, takes[i]) for i in accuracy],
        "resources": [
            {
                "speakers": t["speakers"],
                "duration_s": round(t["duration_s"], 2),
                "utterances": len(t["parts"]),
                "runs": {
                    "chunked": _resources(
                        json.loads((out_dir / f"take{i}-chunked.json").read_text())
                    )
                },
            }
            for i, t in enumerate(takes)
            if t["kind"] == "resources"
        ],
        "margin": {i: json.loads((out_dir / f"take{i}-margin.json").read_text()) for i in accuracy},
    }
    write_json(out_dir / "long-takes-report.json", result)
    path = out_dir / "long-takes-report.md"
    path.write_text(render(result))
    return path
