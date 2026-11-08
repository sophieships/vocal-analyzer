"""Markdown rendering of the PTDB-TUG expansion study report (``benchmarks.ptdb_expansion``)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any


def _fmt(value: object) -> str:
    if isinstance(value, float):
        return f"{value:.4g}"
    return str(value)


def _pct(value: object) -> str:
    return f"{float(value):.1%}"  # type: ignore[arg-type]


def _table(header: Sequence[str], rows: Sequence[Sequence[object]]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(_fmt(cell) for cell in row) + " |" for row in rows]
    return lines


def render_markdown(report: dict[str, Any]) -> str:
    """Render the report tables as Markdown."""
    band_metrics = report["band_metrics"]
    lines = [
        f"# PTDB-TUG expansion: {report['rows']} rows, {report['speakers']} speakers",
        "",
        f"Screen: REF-voiced frames whose EGG F0 differs by more than "
        f"{report['screen_relative_disagreement']:.0%} are masked. Thresholds are the per-row "
        f"{report['threshold_coverage']:.0%} coverage quantile; intervals are 95 % "
        f"speaker-bootstrap intervals over {report['bootstrap_iterations']} draws.",
    ]
    for label in ("unscreened", "screened"):
        section = report[label]
        lines += ["", f"## {label.capitalize()} frames", ""]
        lines += _table(["metric", "pooled"], list(section["pooled"].items()))
        lines.append("")
        lines += _table(
            ["REF F0 band (Hz)", "frames", "speakers", *band_metrics],
            [
                [band["band_hz"], band["frames"], band["speakers"]]
                + [band.get(name, "") for name in band_metrics]
                for band in section["bands"]
            ],
        )
        lines.append("")
        lines += _table(
            [
                *("threshold", "current", "rows passing", "derived", "95 % interval"),
                *("held out odd to even", "even to odd"),
            ],
            [
                [
                    f"{item['metric']} ({item['bound']})",
                    item["current"],
                    _pct(item["current_pass_rate"]),
                    item["derived"],
                    f"{_fmt(item['derived_ci95'][0])} to {_fmt(item['derived_ci95'][1])}",
                    _pct(item["held_out_pass_rate"]["odd_to_even"]),
                    _pct(item["held_out_pass_rate"]["even_to_odd"]),
                ]
                for item in section["thresholds"]
            ],
        )
    lines += ["", "## Screening by speaker", ""]
    lines += _table(
        [
            *("speaker", "rows", "REF voiced", "EGG adjudicated", "EGG unvoiced", "masked"),
            *("mask rate", "of adjudicated"),
        ],
        [
            [
                row["speaker_id"],
                row["rows"],
                row["ref_voiced_frames"],
                row["egg_adjudicated_frames"],
                row["egg_unvoiced_frames"],
                row["masked_frames"],
                _pct(row["mask_rate"]),
                _pct(row["mask_rate_of_adjudicated"]),
            ]
            for row in report["screening_by_speaker"]
        ],
    )
    lines += ["", "## REF auxiliary columns", ""]
    lines += _table(
        ["REF-voiced frames", "count", "voicing probability", "peak correlation"],
        [
            [name, v["frames"], v["voicing_probability"], v["peak_correlation"]]
            for name, v in report["auxiliary_columns"].items()
        ],
    )
    cont = report["continuity"]
    deltas = ", ".join(
        f"{k} {_fmt(v)}" for k, v in sorted(cont.get("largest_abs_delta", {}).items())
    )
    lines += [
        "",
        "## Gold-standard rows against the blessed baseline",
        "",
        f"Baseline `{cont.get('baseline')}`, {cont.get('rows_compared')} rows; largest absolute "
        f"difference per metric: {deltas}.",
        "",
    ]
    return "\n".join(lines)
