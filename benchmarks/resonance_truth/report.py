"""The benchmark's tables in Markdown."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np

from benchmarks.resonance_truth.changes import LENGTHS
from benchmarks.resonance_truth.readings import LOG_READINGS, READINGS
from benchmarks.resonance_truth.score import fooled_by, responds, separation

TITLES = {
    "dispersion": "Whole-recording dispersion",
    "f1_f3": "F1-F3 spacing",
    "gauge": "Live gauge",
    "narrow": "Narrow filter",
    "scale": "Scale, saved",
    "live_scale": "Scale, live",
    "centroid": "Spectral center",
    "treble": "Treble balance",
    "pitch": "Pitch",
}


def _cell(value: float | None, digits: int = 0) -> str:
    return "n/a" if value is None else f"{value:+.{digits}f}"


def _table(header: list[str], rows: list[list[str]]) -> list[str]:
    return [
        "| " + " | ".join(header) + " |",
        "|" + "---|" * len(header),
        *("| " + " | ".join(row) + " |" for row in rows),
        "",
    ]


def _usable_pitches(item: Mapping[str, Any]) -> str:
    return (
        ", ".join(
            name.removesuffix(" Hz") for name, point in item["pitch"].items() if point["usable"]
        )
        or "none"
    )


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload["summary"]
    reactions = payload["reactions"]
    lines = [
        "## Summary",
        "",
        "Withheld counts the length steps for which a reading showed no number.",
        "",
    ]
    rows = []
    for name in READINGS:
        item = summary[name]
        settled = [row[name] for row in reactions if name in row and row[name]["final"] is not None]
        known = [item["half_s"] for item in settled if item["follows"]]
        fooled = fooled_by(item)
        rows.append(
            [
                TITLES[name],
                "n/a" if item["slope"] is None else f"{item['slope']:.2f}",
                f"{item['right']}/{item['steps']}",
                str(len(item["slope_by_voice"]) * len(LENGTHS) - item["steps"]),
                "yes" if responds(item) else "no",
                f"{np.median(known):.1f} s ({len(known)}/{len(settled)})"
                if settled and known
                else "n/a",
                str(len(fooled)) if item["equivalents"]["breathy"]["median"] is not None else "n/a",
                "n/a" if (ratio := separation(item)) is None else f"{ratio:.1f}",
                _usable_pitches(item) if name in LOG_READINGS else "n/a",
            ]
        )
    lines += _table(
        [
            "Reading",
            "Slope",
            "Right way",
            "Withheld",
            "Slope 0.7 to 1.3, every step right",
            "Half of a change",
            "Fooled by (of 15)",
            "Length over unrelated",
            "Pitches it holds at (Hz)",
        ],
        rows,
    )
    lines += [
        "## Same movement as a tract this much shorter (%): median, then worst voice",
        "",
        "Square brackets hold the raw movement (100 x natural log, or dB for treble balance) of a",
        "reading whose slope is below 0.25, because it has no length to compare with.",
        "",
    ]
    changes = summary["dispersion"]["equivalents"]
    rows = []
    for change, info in changes.items():
        if info["group"] == "pitch":
            continue
        cells = [change]
        for name in READINGS:
            item = summary[name]["equivalents"][change]
            if item["median"] is not None:
                cells.append(f"{item['median']:+.0f} ({item['worst']:+.0f})")
            elif item["raw_median"] is not None:
                cells.append(f"[{item['raw_median']:+.0f}, {max(item['raw_all'], key=abs):+.0f}]")
            else:
                cells.append("n/a")
            if 0 < item["voices"] < len(summary[name]["slope_by_voice"]):
                cells[-1] += f" n={item['voices']}"
        rows.append(cells)
    lines += _table(["Change", *(TITLES[name] for name in READINGS)], rows)
    lines += [
        "## By pitch",
        "",
        "Share of a 10% shorter tract shown (median), voices within 0.5 to 1.5 of those with a",
        "reading, and the unchanged voice's movement from 150 Hz (100 x natural log).",
        "",
    ]
    rows = []
    for name in LOG_READINGS:
        rows.append(
            [TITLES[name]]
            + [
                "n/a"
                if point["share_median"] is None
                else f"{point['share_median']:.2f}, {point['good']}/{point['voices']}, "
                + _cell(point["shift"])
                for point in summary[name]["pitch"].values()
            ]
        )
    lines += _table(["Reading", *summary["dispersion"]["pitch"]], rows)
    lines += ["## Slope by voice", ""]
    voices = list(summary["dispersion"]["slope_by_voice"])
    rows = [
        [TITLES[name]]
        + [
            "n/a"
            if (slope := summary[name]["slope_by_voice"][voice]["slope"]) is None
            else f"{slope:.2f}"
            for voice in voices
        ]
        for name in READINGS
    ]
    lines += _table(["Reading", *voices], rows)
    lines += [
        "## Speech without WORLD: slope and steps the right way",
        "",
    ]
    controls = payload["controls"]
    lines += _table(
        ["Reading", *controls],
        [
            [TITLES[name]]
            + [
                "n/a"
                if item[name]["slope"] is None
                else f"{item[name]['slope']:.2f}, {item[name]['right']}/{item[name]['steps']}"
                for item in controls.values()
            ]
            for name in READINGS
        ],
    )
    lines += ["## What the true resonances did, 100 x natural log", ""]
    lines += _table(
        ["Change", "F1-F4 spacing", "F1-F3 spacing", "Average spacing F1-F4"],
        [
            [change, _cell(item["f1_f4"], 1), _cell(item["f1_f3"], 1), _cell(item["average"], 1)]
            for change, item in payload["expected"].items()
        ],
    )
    return "\n".join(lines)
