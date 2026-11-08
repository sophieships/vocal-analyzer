"""Stratified pitch report for an ``svd-egg`` benchmark run.

Frame counts are pooled per group (octave and gross errors over mutually voiced
frames, V/UV agreement over unmasked frames). The spread is a 95% interval from
resampling sessions with replacement, because the six rows of one session share a
speaker.
"""

from __future__ import annotations

import argparse
import json
import random
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

BOOTSTRAP_RESAMPLES = 2000
BOOTSTRAP_SEED = 1365


def _counts(metrics: Mapping[str, float]) -> dict[str, int]:
    frames = int(metrics["frame_count"])
    voiced = int(metrics["reference_voiced_frames"])
    mutual = int(metrics["mutually_voiced_frames"])
    return {
        "frames": frames,
        "masked": int(metrics["masked_frames"]),
        "reference_voiced": voiced,
        "mutually_voiced": mutual,
        "vuv_agree": round(metrics["vuv_agreement"] * frames),
        "missing": round(metrics["missing_rate"] * voiced),
        "octave": round(metrics["octave_error_rate"] * mutual),
        "gross": round(metrics["gross_pitch_error_rate"] * mutual),
    }


def report_rows(results: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Flatten benchmark result rows into the fields the report groups and counts."""
    rows = []
    for result in results:
        source = result["metadata"]["reference_source"]
        metrics = result["result"]["pitch_reference"]["metrics"]
        rows.append(
            {
                "entry_id": result["entry_id"],
                "session": source["session"],
                "task": source["task"],
                "task_class": source["task_class"],
                "sex": source["sex"],
                "age_band": source["age_band"],
                **_counts(metrics),
            }
        )
    return rows


RATES: Mapping[str, tuple[str, str]] = {
    "octave_error_rate": ("octave", "mutually_voiced"),
    "gross_pitch_error_rate": ("gross", "mutually_voiced"),
    "vuv_agreement": ("vuv_agree", "frames"),
    "missing_rate": ("missing", "reference_voiced"),
    "masked_share": ("masked", "all_frames"),
}


def _total(rows: Sequence[Mapping[str, Any]], field: str) -> int:
    if field == "all_frames":
        return sum(int(r["frames"]) + int(r["masked"]) for r in rows)
    return sum(int(r[field]) for r in rows)


def _rate(rows: Sequence[Mapping[str, Any]], name: str) -> float | None:
    numerator, denominator = RATES[name]
    total = _total(rows, denominator)
    return _total(rows, numerator) / total if total else None


def session_interval(
    rows: Sequence[Mapping[str, Any]],
    name: str,
    *,
    resamples: int = BOOTSTRAP_RESAMPLES,
    seed: int = BOOTSTRAP_SEED,
) -> tuple[float, float] | None:
    """Return the 2.5th and 97.5th percentiles of the pooled rate over session resamples."""
    by_session: dict[str, list[Mapping[str, Any]]] = {}
    for row in rows:
        by_session.setdefault(str(row["session"]), []).append(row)
    sessions = sorted(by_session)
    if len(sessions) < 2:
        return None
    generator = random.Random(seed)
    values = []
    for _ in range(resamples):
        sample = [row for _ in sessions for row in by_session[generator.choice(sessions)]]
        value = _rate(sample, name)
        if value is not None:
            values.append(value)
    values.sort()
    return values[int(0.025 * (len(values) - 1))], values[int(0.975 * (len(values) - 1))]


def summarize(rows: Sequence[Mapping[str, Any]], names: Sequence[str]) -> dict[str, Any]:
    """Pooled rates, session intervals and sizes for one group of rows."""
    summary: dict[str, Any] = {
        "rows": len(rows),
        "sessions": len({row["session"] for row in rows}),
        "frames": _total(rows, "frames"),
        "mutually_voiced_frames": _total(rows, "mutually_voiced"),
        "rows_with_octave_error": sum(1 for row in rows if int(row["octave"]) > 0),
    }
    for name in names:
        summary[name] = _rate(rows, name)
        summary[f"{name}_interval"] = session_interval(rows, name)
    return summary


def _grouped(
    rows: Sequence[Mapping[str, Any]],
    key: Callable[[Mapping[str, Any]], str],
    names: Sequence[str],
) -> dict[str, dict[str, Any]]:
    groups: dict[str, list[Mapping[str, Any]]] = {}
    for row in rows:
        groups.setdefault(key(row), []).append(row)
    return {name: summarize(group, names) for name, group in sorted(groups.items())}


def build_report(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    high = [row for row in rows if row["task_class"] == "high"]
    glide = [row for row in rows if row["task_class"] == "glide"]
    errors = ("octave_error_rate", "gross_pitch_error_rate")
    voicing = ("vuv_agreement", "missing_rate", "masked_share")
    return {
        "high_vowels": {
            "all": summarize(high, errors),
            "by_sex": _grouped(high, lambda r: str(r["sex"]), errors),
            "by_sex_and_age_band": _grouped(high, lambda r: f"{r['sex']}:{r['age_band']}", errors),
            "by_task": _grouped(high, lambda r: str(r["task"]), errors),
        },
        "glides": {
            "all": summarize(glide, errors),
            "by_sex": _grouped(glide, lambda r: str(r["sex"]), errors),
            "by_task": _grouped(glide, lambda r: str(r["task"]), errors),
        },
        "voicing": _grouped(rows, lambda r: f"{r['task_class']}:{r['sex']}", voicing),
    }


def _percent(value: Any) -> str:
    return "n/a" if value is None else f"{100 * float(value):.2f}%"


def _interval(value: Any) -> str:
    if value is None:
        return "n/a"
    low, high = value
    return f"{100 * low:.2f} to {100 * high:.2f}%"


def _table(title: str, groups: Mapping[str, Any], names: Sequence[str]) -> list[str]:
    header = (
        "| Group | Rows | Sessions | Frames | " + " | ".join(f"{n} | 95% CI" for n in names) + " |"
    )
    lines = [f"### {title}", "", header, "|" + " --- |" * (4 + 2 * len(names))]
    for group, summary in groups.items():
        cells = [group, str(summary["rows"]), str(summary["sessions"]), str(summary["frames"])]
        for name in names:
            cells += [_percent(summary[name]), _interval(summary[f"{name}_interval"])]
        lines.append("| " + " | ".join(cells) + " |")
    return [*lines, ""]


def render_markdown(report: Mapping[str, Any]) -> str:
    errors = ("octave_error_rate", "gross_pitch_error_rate")
    high, glides = report["high_vowels"], report["glides"]
    lines = ["# SVD EGG pitch report", ""]
    lines += _table(
        "High vowels by sex and age band",
        {"all": high["all"], **high["by_sex"], **high["by_sex_and_age_band"]},
        errors,
    )
    lines += _table("High vowels by vowel", high["by_task"], errors)
    lines += _table(
        "Glides", {"all": glides["all"], **glides["by_sex"], **glides["by_task"]}, errors
    )
    lines += _table(
        "V/UV agreement on unmasked frames",
        report["voicing"],
        ("vuv_agreement", "missing_rate", "masked_share"),
    )
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--json", type=Path, required=True)
    parser.add_argument("--markdown", type=Path, required=True)
    args = parser.parse_args(argv)
    rows = report_rows(json.loads((args.run_dir / "results.json").read_text()))
    report = build_report(rows)
    args.json.write_text(json.dumps(report, indent=2) + "\n")
    args.markdown.write_text(render_markdown(report))


if __name__ == "__main__":
    main()
