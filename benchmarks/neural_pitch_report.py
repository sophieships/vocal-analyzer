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
    return "\n".join(lines)
