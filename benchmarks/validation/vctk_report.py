"""Summarize one VCTK continuity run and record each displayed value or absence."""

from __future__ import annotations

import argparse
import json
import math
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from benchmarks.models import SuiteManifest
from benchmarks.validation import vctk
from vocal_analyzer.benchmark_reader.metric_lookup import numeric_metric
from vocal_analyzer.benchmark_reader.models import BenchmarkFailureRow, BenchmarkResultRow
from vocal_analyzer.benchmark_reader.tolerances import METRIC_TOLERANCES
from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.summaries.metric_registry import (
    MetricCategory,
    build_metric_displays,
    known_metric_keys,
)

# Map compound display extras to their serialized metric paths.
DISPLAY_PARTS = {
    "f0_distribution": {f"pitch.{key}": key for key in ("p5_hz", "p95_hz", "iqr_hz")},
    "per_vowel_coverage": {
        f"formants.per_vowel.evidence.{key}": key for key in ("vowel_class_count", "mean_stability")
    },
}
# Declare the keys so even fields missing from every row get nulls.
METRIC_KEYS = (
    *known_metric_keys(),
    "duration_seconds",
    "sample_rate",
    "num_voiced_frames",
    "speaker_similarity",
    *(path for parts in DISPLAY_PARTS.values() for path in parts),
)


@dataclass
class Row:
    entry_id: str
    speaker_id: str
    sex: str
    accent: str
    task: str
    metrics: dict[str, float | None]
    warnings: list[str]
    warning_reasons: list[str]
    metric_evidence: dict[str, dict]
    error: str | None


def continuity_rows(
    manifest: SuiteManifest,
    results: list[BenchmarkResultRow],
    failures: list[BenchmarkFailureRow],
) -> list[Row]:
    result_by_id = {row["entry_id"]: row for row in results}
    error_by_id = {row["entry_id"]: row["error"] for row in failures}
    expected_ids = {entry.entry_id for entry in manifest.entries}
    if (
        len(result_by_id) + len(error_by_id) != len(results) + len(failures)
        or result_by_id.keys() & error_by_id.keys()
        or result_by_id.keys() | error_by_id.keys() != expected_ids
    ):
        raise ValueError("VCTK run rows do not match the pinned cohort")

    rows = []
    for entry in manifest.entries:
        conditions = entry.recording_conditions or {}
        metrics: dict[str, float | None] = dict.fromkeys((*METRIC_KEYS, *METRIC_TOLERANCES))
        warnings: list[str] = []
        warning_reasons: list[str] = []
        evidence: dict[str, dict] = {}
        if (row := result_by_id.get(entry.entry_id)) is not None:
            metadata = row["metadata"]
            if (
                metadata.get("reference_source") != entry.reference_source
                or metadata.get("recording_conditions") != entry.recording_conditions
                or row["speaker_id"] != entry.speaker_id
                or row["bucket"] != entry.bucket
                or row["dataset"] != entry.dataset
            ):
                raise ValueError(f"VCTK run provenance mismatch for {entry.entry_id}")
            payload = row["result"]
            metrics.update({path: numeric_metric(payload, path) for path in METRIC_TOLERANCES})
            result = AnalysisResult.from_dict(dict(payload))
            for display in build_metric_displays(result):
                if display.category == MetricCategory.WARNING:
                    warning_reasons.append(display.extras.get("reason", display.formatted_value))
                else:
                    value = display.value
                    metrics[display.key] = (
                        value if value is not None and math.isfinite(value) else None
                    )
                    for path, key in DISPLAY_PARTS.get(display.key, {}).items():
                        metrics[path] = numeric_metric(display.extras, key)
            warnings = result.measurement_warnings
            evidence = {key: value.to_dict() for key, value in result.metric_evidence.items()}
        rows.append(
            Row(
                entry.entry_id,
                entry.speaker_id,
                str(conditions["sex"]),
                str(conditions["accent"]),
                entry.bucket,
                metrics,
                warnings,
                warning_reasons,
                evidence,
                error_by_id.get(entry.entry_id),
            )
        )
    keys = set().union(*(row.metrics for row in rows))
    for row in rows:
        row.metrics = {key: row.metrics.get(key) for key in sorted(keys)}
    return rows


def _rate(count: int, total: int) -> str:
    return f"{count}/{total} ({count / total:.1%})" if total else "-"


def _speaker_count(rows: list[Row]) -> int:
    return len({row.speaker_id for row in rows})


def _coverage_table(cells: dict[tuple[str, str], list[Row]]) -> list[str]:
    lines = [
        "| Accent | Release sex label | Speakers | Recordings | Analysis failures | "
        "Any acoustic display missing | Any measurement warning | Scope |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for (accent, sex), cell in sorted(cells.items()):
        speakers = _speaker_count(cell)
        succeeded = [row for row in cell if row.error is None]
        unavailable = sum(
            any(row.metrics[key] is None for key in METRIC_KEYS if key != "speaker_similarity")
            for row in cell
        )
        warned = sum(bool(row.warnings) for row in succeeded)
        scope = "Descriptive only (<5 speakers)" if speakers < 5 else "Descriptive"
        lines.append(
            f"| {accent} | {sex} | {speakers} | {len(cell)} | "
            f"{_rate(len(cell) - len(succeeded), len(cell))} | {_rate(unavailable, len(cell))} | "
            f"{_rate(warned, len(succeeded))} | {scope} |"
        )
    return lines


def _warning_reasons_table(cells: dict[tuple[str, str], list[Row]]) -> list[str]:
    lines = [
        "| Accent | Release sex label | Speakers | Warning | Successful analyses with it |",
        "| --- | --- | ---: | --- | ---: |",
    ]
    for (accent, sex), cell in sorted(cells.items()):
        succeeded = [row for row in cell if row.error is None]
        reasons = Counter(reason for row in succeeded for reason in set(row.warning_reasons))
        for reason, count in sorted(reasons.items(), key=lambda item: (-item[1], item[0])):
            lines.append(
                f"| {accent} | {sex} | {_speaker_count(cell)} | {reason} | "
                f"{_rate(count, len(succeeded))} |"
            )
    return lines


def _missing_table(cells: dict[tuple[str, str], list[Row]]) -> list[str]:
    lines = [
        "| Accent | Release sex label | Speakers | Missing display fields (count / recordings) |",
        "| --- | --- | ---: | --- |",
    ]
    active_keys = sorted(set().union(*(row.metrics for cell in cells.values() for row in cell)))
    for (accent, sex), cell in sorted(cells.items()):
        missing = Counter(
            key for row in cell for key, value in row.metrics.items() if value is None
        )
        details = ", ".join(
            f"`{key}` {_rate(missing[key], len(cell))}" for key in active_keys if missing[key]
        )
        lines.append(f"| {accent} | {sex} | {_speaker_count(cell)} | {details or 'None'} |")
    return lines


def _ceilings_table(groups: dict[tuple[str, str], list[Row]]) -> list[str]:
    columns = sorted(groups)
    column_names = " | ".join(f"{sex} {task} (recordings)" for sex, task in columns)
    lines = [
        f"| Whole-recording ceiling (Hz) | {column_names} |",
        "| --- | " + " | ".join(["---:"] * len(columns)) + " |",
    ]
    counts = [Counter(row.metrics["formant_ceiling_hz"] for row in groups[key]) for key in columns]
    ceilings = sorted({value for count in counts for value in count if value is not None})
    for ceiling in ceilings:
        lines.append(
            f"| {ceiling:.0f} | " + " | ".join(str(count[ceiling]) for count in counts) + " |"
        )
    lines.append("| Missing | " + " | ".join(str(count[None]) for count in counts) + " |")
    return lines


def _distribution_table(groups: dict[tuple[str, str], list[Row]]) -> list[str]:
    lines = [
        "| Metric | Unit | Release sex label | Task | Speakers with values | Values (recordings) | "
        "Min | P25 | Median | P75 | Max |",
        "| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for key, label, unit in (
        ("formant_dispersion", "Formant dispersion", "Hz"),
        ("vtl_cm", "Apparent tract length", "cm"),
    ):
        for (sex, task), cell in sorted(groups.items()):
            observed = [row for row in cell if row.metrics[key] is not None]
            values = [row.metrics[key] for row in observed]
            points = np.percentile(values, [0, 25, 50, 75, 100]) if values else []
            spread = " | ".join(f"{point:.2f}" for point in points) or "- | - | - | - | -"
            lines.append(
                f"| {label} | {unit} | {sex} | {task} | {_speaker_count(observed)} | "
                f"{len(values)} | {spread} |"
            )
    return lines


def render(rows: list[Row]) -> str:
    cells: dict[tuple[str, str], list[Row]] = defaultdict(list)
    groups: dict[tuple[str, str], list[Row]] = defaultdict(list)
    for row in rows:
        cells[row.accent, row.sex].append(row)
        cells["All selected accents", row.sex].append(row)
        groups[row.sex, row.task].append(row)
        groups[row.sex, "all"].append(row)
    return "\n".join(
        [
            "## Missing output and measurement warnings",
            "",
            "Missing rates use all scheduled recordings, including failed analyses. The row-level",
            "acoustic missing rate uses canonical fields except speaker similarity, which requires",
            "enrollment. The warning rate is the share of successful analyses with a warning.",
            "Cells under five speakers are descriptive only.",
            "",
            *_coverage_table(cells),
            "",
            "## Measurement warnings by reason",
            "",
            "Recording-quality warnings are listed by reason code; any other warning by its",
            "text. A recording with several warnings counts once under each. Cells with no",
            "warning have no rows.",
            "",
            *_warning_reasons_table(cells),
            "",
            "## Missing values by display field",
            "",
            "Dotted fields include comparison paths and compound display components.",
            "Unlisted fields have zero missing values in that cell. The per-row JSON includes",
            "nulls, warning text, structured metric confidence and analysis failure messages.",
            "",
            *_missing_table(cells),
            "",
            "## Whole-recording formant ceilings",
            "",
            "F and M are the release sex labels. For each sex, the all column pools the",
            "two tasks. Each speaker contributes one Rainbow and ten sentences.",
            "",
            *_ceilings_table(groups),
            "",
            "## Whole-recording formant dispersion and apparent tract length",
            "",
            "Recording-level quantiles describe this sample. Within each pooled group, each",
            "sentence and assembled Rainbow reading receive the same weight.",
            "",
            *_distribution_table(groups),
            "",
        ]
    )


def check_run_metadata(metadata: dict[str, object]) -> None:
    """Refuse a run of another manifest, or one whose ceilings were not searched."""
    if metadata.get("suite") != vctk.SUITE or metadata.get("baseline_version") != vctk.VERSION:
        raise ValueError("The run must use the current VCTK continuity manifest")
    if metadata.get("corridor") != "on":
        raise ValueError("The run must use --corridor on, or the ceiling table has no spread")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument(
        "--rows", type=Path, required=True, help="Output JSON path for continuity rows."
    )
    args = parser.parse_args()
    check_run_metadata(json.loads((args.run_dir / "metadata.json").read_text()))
    results = json.loads((args.run_dir / "results.json").read_text())
    failures = json.loads((args.run_dir / "failures.json").read_text())
    try:
        rows = continuity_rows(vctk.build_manifest(), results, failures)
    except ValueError as exc:
        parser.exit(1, f"{exc}\n")
    args.rows.write_text(json.dumps([asdict(row) for row in rows], indent=2) + "\n")
    print(render(rows), end="")


if __name__ == "__main__":
    main()
