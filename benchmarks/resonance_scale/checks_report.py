"""Summaries and the markdown report of the resonance scale checks (``checks.py``).

``results`` maps each speaker to its records by condition name. A change is 100 times
the natural log of the scale after over the scale before; a withheld reading has none. Each
check's summary is a list of tables (a title, the columns and numeric rows) and notes, which
``render_markdown`` prints as they are.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from itertools import pairwise
from typing import Any

import numpy as np

from vocal_analyzer.engine.quality import SNR_WARNING_THRESHOLD_DB
from vocal_analyzer.engine.resonance_scale import SHIFTS, scale_of

Results = dict[str, dict[str, Any]]
Table = dict[str, Any]
BASELINE = "formant:1.00"
F0_BANDS_HZ = (0.0, 150.0, 300.0, 450.0, math.inf)
FILTERED_KINDS = ("lowpass", "narrowband")
WITHHELD = ("too_few_voiced_frames", "scale_out_of_range", "too_little_sound_variety")
SPREAD = ["n", "Median", "SD", "Largest"]
CHANGE = [*SPREAD, "Interval excludes the baseline", "Withheld"]
COMPETITOR_MIN_BINS = 8
MARGIN_THRESHOLDS = (0.1, 0.2, 0.3, 0.4, 0.5)
WRONG_ABOVE = 5.0
GOOD_WITHIN = 2.5
LOW_SLOPE = 0.80


def change(after: dict[str, Any], before: dict[str, Any]) -> float | None:
    if "scale" not in after or "scale" not in before:
        return None
    return 100.0 * math.log(after["scale"] / before["scale"])


def covers(after: dict[str, Any], before: dict[str, Any], ratio: float) -> bool:
    """Whether the ratio range the two intervals allow, from after's low over before's high
    to after's high over before's low, holds ``ratio``."""
    return after["low"] / before["high"] <= ratio <= after["high"] / before["low"]


def spread(values: Sequence[float]) -> list[float | None]:
    """n, median, SD and largest absolute value."""
    if not values:
        return [0, None, None, None]
    array = np.asarray(values, dtype=float)
    sd = float(np.std(array, ddof=1)) if len(array) > 1 else 0.0
    return [len(array), float(np.median(array)), sd, float(np.abs(array).max())]


def p95_abs(values: Sequence[float]) -> float | None:
    return float(np.percentile(np.abs(values), 95)) if len(values) else None


def slope(true: Sequence[float], measured: Sequence[float]) -> float:
    """Least-squares slope of measured on true change, with an intercept."""
    return float(np.polyfit(np.asarray(true, float), np.asarray(measured, float), 1)[0])


def separation(unfiltered: Sequence[float], filtered: Sequence[float]) -> tuple[float, int]:
    """The threshold, at a midpoint between neighbouring sorted values, that calls a value
    below it filtered with the fewest errors, and its error count."""
    values = np.sort(np.concatenate([unfiltered, filtered]))
    candidates = (values[1:] + values[:-1]) / 2.0
    errors = [
        int((np.less(unfiltered, t)).sum() + np.greater_equal(filtered, t).sum())
        for t in candidates
    ]
    best = int(np.argmin(errors))
    return float(candidates[best]), errors[best]


def _names(results: Results, kind: str) -> list[str]:
    first = next(iter(results.values()), {})
    return [n for n in first if n.partition(":")[0] == kind]


def _value(name: str) -> float:
    return float(name.partition(":")[2])


def _label(name: str) -> str:
    return name.partition(":")[2]


def _changes(results: Results, name: str, base: str) -> list[float]:
    values = (change(r[name], r[base]) for r in results.values())
    return [v for v in values if v is not None]


def _change_row(results: Results, name: str, base: str) -> list[Any]:
    """Spread of the change, how often the interval after excludes the scale before, and how
    many readings are withheld."""
    pairs = [(r[name], r[base]) for r in results.values() if change(r[name], r[base]) is not None]
    excluded = sum(not a["low"] <= b["scale"] <= a["high"] for a, b in pairs)
    return [*spread(_changes(results, name, base)), excluded, len(results) - len(pairs)]


def _table(title: str, columns: Sequence[str], rows: list[list[Any]]) -> Table:
    return {"title": title, "columns": list(columns), "rows": rows}


def local_minima(curve: Sequence[float]) -> list[int]:
    """Indices lower than both neighbours; an end point needs only its one neighbour higher.
    A run of equal values counts once, at its first index."""
    values = np.asarray(curve, dtype=float)
    starts = np.flatnonzero(np.concatenate(([True], values[1:] != values[:-1])))
    runs = values[starts]
    lower_left = np.concatenate(([True], runs[1:] < runs[:-1]))
    lower_right = np.concatenate((runs[:-1] < runs[1:], [True]))
    return [int(i) for i in starts[lower_left & lower_right]]


def curve_shape(curve: Sequence[float]) -> dict[str, Any]:
    """The curve's depth (maximum minus the arg-min's cost), its competitor (the lowest local
    minimum at least ``COMPETITOR_MIN_BINS`` from the arg-min) as a scale, and the margin: the
    competitor's cost above the arg-min's as a share of the depth, 1.0 with no competitor."""
    values = np.asarray(curve, dtype=float)
    best = int(np.argmin(values))
    depth = float(values.max() - values[best])
    rivals = [i for i in local_minima(values) if abs(i - best) >= COMPETITOR_MIN_BINS]
    if not rivals:
        return {"margin": 1.0, "depth": depth, "competitor_scale": None}
    rival = min(rivals, key=lambda i: values[i])
    return {
        "margin": float(values[rival] - values[best]) / depth,
        "depth": depth,
        "competitor_scale": round(scale_of(float(SHIFTS[rival])), 4),
    }


def curve_shapes(results: Results) -> dict[str, dict[str, dict[str, Any]]]:
    """``curve_shape`` of every condition that kept a cost curve, by speaker and condition."""
    return {
        speaker: {n: curve_shape(r["cost_curve"]) for n, r in records.items() if "cost_curve" in r}
        for speaker, records in results.items()
    }


def _speaker_slopes(
    results: Results, names: Sequence[str], kept: Callable[[str, str], bool] = lambda s, n: True
) -> list[float]:
    """Per speaker, the slope of measured on true formant change through the 1.00 baseline at
    zero and each ratio in ``names`` that has a reading and is ``kept``; three points or more."""
    slopes = []
    for speaker, record in results.items():
        points = [(0.0, 0.0)] if "scale" in record[BASELINE] else []
        for name in names:
            value = change(record[name], record[BASELINE])
            if value is not None and kept(speaker, name):
                points.append((100.0 * math.log(_value(name)), value))
        if len(points) >= 3:
            slopes.append(slope(*zip(*points, strict=True)))
    return slopes


def _competitors(results: Results, names: Sequence[str]) -> list[Table]:
    """How often the formant conditions' curves have a close competing minimum, and what
    withholding a reading whose margin is under a threshold would remove."""
    shapes = curve_shapes(results)
    limit = MARGIN_THRESHOLDS[-1]
    per_condition = []
    for name in ["original", BASELINE, *names]:
        found = [s[name] for s in shapes.values() if name in s]
        close = sum(shape["margin"] < limit for shape in found)
        depth = float(np.median([shape["depth"] for shape in found])) if found else None
        per_condition.append([name.partition(":")[2] or name, len(found), close, depth])
    errors = [
        (speaker, name, value - 100.0 * math.log(_value(name)))
        for speaker, record in results.items()
        for name in names
        if (value := change(record[name], record[BASELINE])) is not None
    ]
    margins = {(s, n): shapes[s][n]["margin"] for s, n, _ in errors}
    originals = [
        shapes[s]["original"]["margin"] for s, r in results.items() if "scale" in r["original"]
    ]
    rows = []
    for threshold in (None, *MARGIN_THRESHOLDS):

        def kept(speaker: str, name: str, threshold: float | None = threshold) -> bool:
            return threshold is None or margins[(speaker, name)] >= threshold

        removed = [abs(e) for s, n, e in errors if not kept(s, n)]
        left = [abs(e) for s, n, e in errors if kept(s, n)]
        slopes = _speaker_slopes(results, names, kept)
        rows.append(
            [
                "none" if threshold is None else threshold,
                len(removed),
                sum(e > WRONG_ABOVE for e in removed),
                sum(e <= GOOD_WITHIN for e in removed),
                sum(e > WRONG_ABOVE for e in left),
                0 if threshold is None else sum(m < threshold for m in originals),
                len(slopes),
                float(np.median(slopes)) if slopes else None,
                min(slopes, default=None),
                sum(s < LOW_SLOPE for s in slopes),
            ]
        )
    return [
        _table(
            "Competing minima of the cost curve, formant check",
            ["Ratio", "Curves", f"Competitor with margin under {limit}", "Median depth"],
            per_condition,
        ),
        _table(
            f"Withholding a formant reading when its margin is under a threshold; wrong is an"
            f" absolute error over {WRONG_ABOVE:g}, good one of {GOOD_WITHIN:g} or less",
            [
                "Threshold",
                "Withheld",
                "Wrong removed",
                "Good lost",
                "Wrong left",
                "Originals withheld",
                "Slopes, n",
                "Slope, median",
                "Slope, min",
                f"Slopes under {LOW_SLOPE:.2f}",
            ],
            rows,
        ),
    ]


def _formant(results: Results) -> dict[str, Any]:
    names = [n for n in _names(results, "formant") if n != BASELINE]
    rows = []
    for name in names:
        pairs = [(r[name], r[BASELINE]) for r in results.values()]
        covered = sum(covers(a, b, _value(name)) for a, b in pairs if change(a, b) is not None)
        true = 100.0 * math.log(_value(name))
        rows.append([_label(name), true, *_change_row(results, name, BASELINE), covered])
    slopes = _speaker_slopes(results, names)
    vocoder = [["original to 1.00", None, *_change_row(results, BASELINE, "original"), None]]
    return {
        "tables": [
            _table(
                "Known formant change, from the 1.00 resynthesis",
                ["Ratio", "True", *CHANGE, "Intervals cover the ratio"],
                vocoder + rows,
            ),
            _table(
                "Slope of measured on true change, per speaker",
                ["n", "Median", "Min", "Max"],
                [[len(slopes), float(np.median(slopes)), min(slopes), max(slopes)]]
                if slopes
                else [],
            ),
            *_competitors(results, names),
        ]
    }


def _pitch(results: Results) -> dict[str, Any]:
    rows, banded = [], []
    for name in _names(results, "f0"):
        imposed = [r[name]["imposed_median_f0_hz"] for r in results.values()]
        rows.append(
            [_label(name), min(imposed), max(imposed), *_change_row(results, name, BASELINE)]
        )
        banded += [
            (r[name]["imposed_median_f0_hz"], v)
            for r in results.values()
            if (v := change(r[name], r[BASELINE])) is not None
        ]
    bands = []
    for lo, hi in pairwise(F0_BANDS_HZ):
        values = [v for f0, v in banded if lo <= f0 < hi]
        label = f"{lo:.0f} and above" if math.isinf(hi) else f"{lo:.0f} to under {hi:.0f}"
        bands.append([label, *spread(values), p95_abs(values)])
    return {
        "tables": [
            _table(
                "F0 scaled, envelope fixed, from the 1.00 resynthesis",
                ["Factor", "Imposed median F0, lowest", "Highest", *CHANGE],
                rows,
            ),
            _table(
                "The same changes by imposed median F0, all factors",
                ["Imposed median F0 (Hz)", *SPREAD, "95th percentile of the absolute change"],
                bands,
            ),
        ]
    }


def _breathy(results: Results) -> dict[str, Any]:
    rows = [
        [_label(n), *_change_row(results, n, BASELINE)] for n in _names(results, "aperiodicity")
    ]
    return {
        "tables": [
            _table(
                "Aperiodicity raised, envelope fixed, from the 1.00 resynthesis",
                ["Gain (dB)", *CHANGE],
                rows,
            )
        ]
    }


def _noise(results: Results) -> dict[str, Any]:
    rows = []
    for name in ["original", *_names(results, "snr")]:
        estimates = [r[name]["snr_db"] for r in results.values() if r[name]["snr_db"] is not None]
        warned = [
            r
            for r in results.values()
            if r[name]["snr_db"] is not None and r[name]["snr_db"] < SNR_WARNING_THRESHOLD_DB
        ]
        unwarned = [
            abs(v)
            for r in results.values()
            if r not in warned
            if (v := change(r[name], r["original"])) is not None
        ]
        rows.append(
            [
                _label(name) or "clean",
                *_change_row(results, name, "original"),
                float(np.median(estimates)) if estimates else None,
                len(warned),
                max(unwarned) if unwarned else None,
            ]
        )
    return {
        "tables": [
            _table(
                "White noise, from the original",
                [
                    "SNR (dB)",
                    *CHANGE,
                    "Estimated SNR, median",
                    "Warned (estimate under 30 dB)",
                    "Largest change unwarned",
                ],
                rows,
            )
        ]
    }


def _channel(results: Results) -> dict[str, Any]:
    filtered = [n for kind in FILTERED_KINDS for n in _names(results, kind)]
    unfiltered = ["original", *_names(results, "snr")]

    def levels(names: Sequence[str]) -> list[float]:
        return [
            r[n]["high_band_db"]
            for n in names
            for r in results.values()
            if r[n]["high_band_db"] is not None
        ]

    statistic = [
        [
            n,
            len(v := levels([n])),
            min(v, default=None),
            float(np.median(v)) if v else None,
            max(v, default=None),
        ]
        for n in unfiltered + filtered
    ]
    threshold, errors = separation(levels(unfiltered), levels(filtered))
    return {
        "tables": [
            _table(
                "Channel, from the original",
                ["Channel", *CHANGE],
                [[n, *_change_row(results, n, "original")] for n in filtered],
            ),
            _table(
                "High-band level (dB): harmonics at 3.6 to 5.5 kHz minus those at 1 to 3.4 kHz",
                ["Recording", "n", "Min", "Median", "Max"],
                statistic,
            ),
            _table(
                "Fewest-error threshold, filtered below it, against original and noise",
                ["Threshold (dB)", "Errors"],
                [[threshold, errors]],
            ),
        ]
    }


def _content(results: Results) -> dict[str, Any]:
    columns = ("restricted", "contiguous", "random")
    rows = []
    for m in sorted({d["m"] for r in results.values() for d in r["content"]["draws"]}):
        drawn = [
            (r["content"]["full"], d)
            for r in results.values()
            for d in r["content"]["draws"]
            if d["m"] == m
        ]
        kept = [d["frames"] for _, d in drawn if "scale" in d["restricted"]]
        reasons = [d["restricted"].get("withheld") for _, d in drawn]
        row = [m, len(drawn), *(reasons.count(r) for r in WITHHELD), len(kept)]
        row.append(int(np.median(kept)) if kept else None)
        for column in columns:
            values = [
                abs(v)
                for full, d in drawn
                if column in d
                if (v := change(d[column], full)) is not None
            ]
            row += [len(values), p95_abs(values)]
        rows.append(row)
    return {
        "tables": [
            _table(
                "Narrow content: absolute change from the speaker's full fit",
                [
                    "m",
                    "Draws",
                    *(f"Withheld, {r.replace('_', ' ')}" for r in WITHHELD),
                    "Kept",
                    "Median frames",
                    *(
                        f"{c.capitalize()}{h}"
                        for c in columns
                        for h in (", n", ", 95th percentile")
                    ),
                ],
                rows,
            )
        ]
    }


SUMMARIES: dict[str, Callable[[Results], dict[str, Any]]] = {
    "formant": _formant,
    "pitch": _pitch,
    "breathy": _breathy,
    "noise": _noise,
    "channel": _channel,
    "content": _content,
}


def summarize(results: Results, checks: Sequence[str]) -> dict[str, Any]:
    return {check: SUMMARIES[check](results) for check in checks}


def _cell(value: object) -> str:
    if value is None:
        return "n/a"
    return f"{value:.2f}" if isinstance(value, float) else str(value)


def render_markdown(summary: dict[str, Any], *, material: str) -> str:
    """``material`` is the opening sentence, naming what was measured."""
    lines = [
        f"{material} Changes are 100 times the natural log of the ratio; Largest is the "
        "largest absolute value."
    ]
    for table in (t for check in summary.values() for t in check["tables"]):
        lines += [
            "",
            f"**{table['title']}**",
            "",
            "| " + " | ".join(table["columns"]) + " |",
            "|" + "---|" * len(table["columns"]),
        ]
        lines += ["| " + " | ".join(_cell(c) for c in row) + " |" for row in table["rows"]]
    return "\n".join(lines)
