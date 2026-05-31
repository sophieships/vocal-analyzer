"""Export openSMILE eGeMAPSv02 jitter/shimmer comparator rows.

The benchmark harness consumes a small CSV schema rather than importing
openSMILE at runtime. This module is the reproducible bridge from normalized
benchmark WAVs to that frozen offline comparator CSV.
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections.abc import Iterable, Mapping, Sequence
from importlib.metadata import PackageNotFoundError, version
from math import isfinite
from pathlib import Path
from typing import Any, Final

from benchmarks.download import materialize_entry
from benchmarks.models import CorpusEntry
from benchmarks.normalize import normalize_entry
from benchmarks.suites import manifest_for_subset, subset_choices, suite_choices

CSV_COLUMNS: Final[tuple[str, ...]] = (
    "entry_id",
    "comparator",
    "tool",
    "tool_version",
    "workflow_version",
    "metric_path",
    "value",
    "unit",
    "source_column",
    "notes",
)
WORKFLOW_VERSION: Final[str] = "opensmile-egemaps-v1"
JITTER_SOURCE_COLUMN: Final[str] = "jitterLocal_sma3nz_amean"
SHIMMER_DB_SOURCE_COLUMN: Final[str] = "shimmerLocaldB_sma3nz_amean"


def _opensmile_version() -> str:
    try:
        return version("opensmile")
    except PackageNotFoundError:
        return "unknown"


def tool_version_label() -> str:
    return (
        f"opensmile-python {_opensmile_version()}; "
        "FeatureSet=eGeMAPSv02; FeatureLevel=Functionals"
    )


def _finite_float(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    converted = float(value)
    return converted if isfinite(converted) else None


def rows_from_features(
    entry_id: str,
    features: Mapping[str, object],
    *,
    tool_version: str | None = None,
) -> list[dict[str, str]]:
    """Convert one openSMILE feature row into comparator CSV rows.

    eGeMAPSv02 exposes local jitter as a fraction and local shimmer as dB.
    Vocal Analyzer reports jitter/shimmer in percent, so jitter is multiplied
    by 100. For shimmer, the dB amplitude ratio is converted back to a
    relative amplitude percentage: ``(10 ** (dB / 20) - 1) * 100``. This is a
    deterministic acoustic agreement check, not a claim that openSMILE's dB
    functional is identical to Praat's local shimmer percentage.

    eGeMAPSv02 does not include CPP/CPPS; CPPS remains on the existing
    analyzer-captured continuity fixture until a VoiceSauce/COVAREP export is
    added.
    """
    stamped_tool_version = tool_version or tool_version_label()
    rows: list[dict[str, str]] = []

    jitter_fraction = _finite_float(features.get(JITTER_SOURCE_COLUMN))
    if jitter_fraction is not None:
        rows.append(
            _row(
                entry_id=entry_id,
                metric_path="voice_quality.jitter_local_percent",
                value=jitter_fraction * 100.0,
                unit="%",
                source_column=JITTER_SOURCE_COLUMN,
                tool_version=stamped_tool_version,
                notes=(
                    "openSMILE eGeMAPSv02 jitterLocal fraction converted to percent; "
                    "acoustic comparator only."
                ),
            )
        )

    shimmer_db = _finite_float(features.get(SHIMMER_DB_SOURCE_COLUMN))
    if shimmer_db is not None:
        shimmer_percent = (10 ** (shimmer_db / 20.0) - 1.0) * 100.0
        rows.append(
            _row(
                entry_id=entry_id,
                metric_path="voice_quality.shimmer_local_percent",
                value=shimmer_percent,
                unit="%",
                source_column=SHIMMER_DB_SOURCE_COLUMN,
                tool_version=stamped_tool_version,
                notes=(
                    "openSMILE eGeMAPSv02 shimmerLocaldB converted to amplitude "
                    "ratio percent; acoustic comparator only."
                ),
            )
        )

    return rows


def _row(
    *,
    entry_id: str,
    metric_path: str,
    value: float,
    unit: str,
    source_column: str,
    tool_version: str,
    notes: str,
) -> dict[str, str]:
    return {
        "entry_id": entry_id,
        "comparator": "voice_quality_offline",
        "tool": "openSMILE",
        "tool_version": tool_version,
        "workflow_version": WORKFLOW_VERSION,
        "metric_path": metric_path,
        "value": f"{value:.9g}",
        "unit": unit,
        "source_column": source_column,
        "notes": notes,
    }


def _load_opensmile() -> Any:
    try:
        import opensmile
    except ImportError as exc:
        raise RuntimeError(
            "opensmile is not installed. Install it with: "
            "uv sync --extra validation-comparators"
        ) from exc
    return opensmile


def _smile_extractor() -> Any:
    opensmile = _load_opensmile()
    return opensmile.Smile(
        feature_set=opensmile.FeatureSet.eGeMAPSv02,
        feature_level=opensmile.FeatureLevel.Functionals,
    )


def export_audio_file(entry_id: str, audio_path: Path) -> list[dict[str, str]]:
    """Run openSMILE on one WAV and return schema-ready comparator rows."""
    smile = _smile_extractor()
    frame = smile.process_file(str(audio_path))
    if frame.empty:
        return []
    features = {
        str(column): value
        for column, value in frame.iloc[0].to_dict().items()
    }
    return rows_from_features(entry_id, features)


def _selected_entries(
    entries: Iterable[CorpusEntry],
    requested_entry_ids: Sequence[str],
) -> list[CorpusEntry]:
    requested = set(requested_entry_ids)
    if requested:
        selected = [entry for entry in entries if entry.entry_id in requested]
        missing = sorted(requested - {entry.entry_id for entry in selected})
        if missing:
            raise ValueError(f"Unknown entry_id(s): {', '.join(missing)}")
        return selected
    return [entry for entry in entries if entry.dataset == "synthetic_voice_quality"]


def export_manifest_entries(
    *,
    suite: str = "gold-standard",
    subset: str = "all",
    entry_ids: Sequence[str] = (),
    force: bool = False,
) -> list[dict[str, str]]:
    manifest = manifest_for_subset(suite, subset)
    rows: list[dict[str, str]] = []
    for entry in _selected_entries(manifest.entries, entry_ids):
        raw_path = materialize_entry(manifest, entry, force=force)
        normalized_path = normalize_entry(manifest, entry, raw_path, force=force)
        rows.extend(export_audio_file(entry.entry_id, normalized_path))
    return rows


def write_rows(rows: Sequence[Mapping[str, str]], output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=CSV_COLUMNS,
            extrasaction="raise",
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(rows)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Export openSMILE eGeMAPSv02 jitter/shimmer comparator CSV rows.",
    )
    parser.add_argument("--suite", choices=suite_choices(), default="gold-standard")
    parser.add_argument("--subset", choices=subset_choices(), default="all")
    parser.add_argument(
        "--entry-id",
        action="append",
        default=[],
        help=(
            "Benchmark entry_id to export. Defaults to the suite's "
            "synthetic_voice_quality rows."
        ),
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--force", action="store_true", help="Rebuild cached audio.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        rows = export_manifest_entries(
            suite=args.suite,
            subset=args.subset,
            entry_ids=args.entry_id,
            force=args.force,
        )
    except (RuntimeError, ValueError) as exc:
        parser.exit(2, f"error: {exc}\n")
    write_rows(rows, args.output)
    print(f"Wrote {len(rows)} rows to {args.output}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
