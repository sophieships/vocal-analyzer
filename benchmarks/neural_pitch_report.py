"""Markdown summary tables for the neural pitch benchmark (benchmarks/neural_pitch.py)."""

from __future__ import annotations

from typing import Any

METHODS = ("baseline", "candidate", "candidate_ungated", "hybrid")


_SUMMARY_COLUMNS = (
    ("octave_error_rate", "octave err"),
    ("gross_pitch_error_rate", "GPE 20%"),
    ("missing_rate", "missing"),
    ("false_voiced_rate", "false voiced"),
    ("vuv_agreement", "V/UV agree"),
    ("fine_pitch_mae_hz", "fine MAE Hz"),
    ("fine_pitch_bias_hz", "fine bias Hz"),
)


def _table_rows(name: str, metrics: dict[str, Any], timing: dict[str, Any] | None) -> str:
    cells = [f"{metrics[key]:.4g}" for key, _ in _SUMMARY_COLUMNS]
    rtf = "" if timing is None else f"{timing['median_s_per_audio_s']:.4g}"
    return f"| {name} | {metrics['mutually_voiced_frames']} | " + " | ".join(cells) + f" | {rtf} |"


def render_summary(results: dict[str, Any]) -> str:
    """Render the per-recording and pooled metric tables as Markdown."""
    header = (
        "| method | scored frames | "
        + " | ".join(title for _, title in _SUMMARY_COLUMNS)
        + " | s per audio s (median) |\n|"
        + "---|" * (len(_SUMMARY_COLUMNS) + 3)
    )
    lines = ["# Neural pitch benchmark", "", f"Runs per recording: {results['runs']}", ""]
    lines += [f"Hybrid rule: {results['hybrid_rule']}", ""]
    for take in results["takes"]:
        ambiguous = take["metrics"]["baseline"]["ambiguous_frames"]
        lines += [
            f"## Take {take['take_id']} ({take['duration_s']} s, {ambiguous} ambiguous frames)",
            "",
            header,
        ]
        lines += [_table_rows(n, take["metrics"][n], take["timing"].get(n)) for n in METHODS]
        for segment in take["segments"]:
            lines += [
                "",
                f"### Segment {segment['label']} ({segment['start_s']}-{segment['end_s']} s)",
                "",
                header,
            ]
            lines += [_table_rows(n, segment["metrics"][n], None) for n in METHODS]
        lines.append("")
    ptdb = results.get("ptdb")
    if ptdb and ptdb["rows"]:
        lines += [f"## PTDB-TUG pooled ({len(ptdb['rows'])} rows)", "", header]
        lines += [_table_rows(n, ptdb["pooled_metrics"][n], None) for n in METHODS]
        lines.append("")
    world = results.get("world")
    if world and world["rows"]:
        lines += [f"## WORLD imposed F0 pooled ({len(world['rows'])} rows)", "", header]
        lines += [_table_rows(n, world["pooled_metrics"][n], None) for n in METHODS]
        for key, pooled in world["pooled_by"].items():
            lines += ["", f"### WORLD by {key}", "", _STRATUM_HEADER]
            for value, metrics in pooled.items():
                count = sum(1 for row in world["rows"] if row["strata"][key] == value)
                lines += [_stratum_row(value, count, n, metrics[n]) for n in METHODS]
        lines.append("")
    singing = results.get("vocadito")
    if singing and singing["rows"]:
        lines += [f"## Vocadito pooled ({len(singing['rows'])} excerpts)", "", header]
        lines += [_table_rows(n, singing["pooled_metrics"][n], None) for n in METHODS]
        lines += ["", "### Vocadito by excerpt", "", _STRATUM_HEADER]
        for row in singing["rows"]:
            label = f"{row['entry_id']} ({row['strata']['singer']})"
            lines += [_stratum_row(label, 1, n, row["metrics"][n]) for n in METHODS]
        lines.append("")
    return "\n".join(lines)


_STRATUM_HEADER = (
    "| stratum | rows | method | scored frames | octave errors | octave err | GPE 20% "
    "| fine MAE Hz | fine bias Hz | missing | false voiced |\n|" + "---|" * 11
)


def _stratum_row(value: str, rows: int, method: str, metrics: dict[str, Any]) -> str:
    frames = metrics["mutually_voiced_frames"]
    octave_errors = round(metrics["octave_error_rate"] * frames)
    cells = [
        f"{metrics[key]:.4g}"
        for key in (
            "octave_error_rate",
            "gross_pitch_error_rate",
            "fine_pitch_mae_hz",
            "fine_pitch_bias_hz",
            "missing_rate",
            "false_voiced_rate",
        )
    ]
    return (
        f"| {value} | {rows} | {method} | {frames} | {octave_errors} | " + " | ".join(cells) + " |"
    )
