"""Measure how far the headline metrics move when one recording is re-encoded.

Each public-seed corpus entry is analysed as its normalized 44.1 kHz WAV (the
reference), analysed a second time, transcoded to MP3 at two bitrates and
resampled to three rates. The spread of each variant against the reference is the
evidence for the band-edge tolerance documented in
``docs/design/band-edge-tolerance.md``. Analysis uses the default
``AnalysisConfig`` that the app uses, not the pinned benchmark configuration.
"""

from __future__ import annotations

import argparse
import json
import tempfile
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from functools import partial
from pathlib import Path

import numpy as np

from benchmarks.controls import _mp3_transcode_with_bitrate, _sample_rate_variant
from benchmarks.metric_lookup import numeric_metric
from benchmarks.normalize import normalize_manifest
from benchmarks.suites import manifest_for_subset
from vocal_analyzer.engine.analyzer import AnalysisConfig, analyze_file

HEADLINE_METRICS: dict[str, str] = {
    "median_f0_hz": "pitch.median",
    "formant_dispersion_hz": "formants.formant_dispersion_hz",
    "expressiveness_st": "pitch.std_dev_semitones",
}


@dataclass(frozen=True)
class Variant:
    """One way of presenting the same recording to the analyzer again."""

    variant_id: str
    suffix: str
    make: Callable[[Path, Path], None]


def _copy_reference(input_path: Path, output_path: Path) -> None:
    output_path.write_bytes(input_path.read_bytes())


VARIANTS: tuple[Variant, ...] = (
    Variant("reanalysis", ".wav", _copy_reference),
    Variant("mp3-128k", ".mp3", partial(_mp3_transcode_with_bitrate, bitrate_kbps=128)),
    Variant("mp3-64k", ".mp3", partial(_mp3_transcode_with_bitrate, bitrate_kbps=64)),
    Variant("resample-48k", ".wav", partial(_sample_rate_variant, sample_rate=48_000)),
    Variant("resample-22k", ".wav", partial(_sample_rate_variant, sample_rate=22_050)),
    Variant("resample-16k", ".wav", partial(_sample_rate_variant, sample_rate=16_000)),
)

MetricValues = dict[str, float | None]


def _headline_values(path: Path, config: AnalysisConfig) -> MetricValues:
    payload = analyze_file(path, config=config).to_dict()
    return {name: numeric_metric(payload, key) for name, key in HEADLINE_METRICS.items()}


def measure_entry(entry_id: str, reference_path: Path, config: AnalysisConfig) -> dict[str, object]:
    """Analyse one entry's reference WAV and every variant of it."""
    values: dict[str, MetricValues] = {"reference": _headline_values(reference_path, config)}
    with tempfile.TemporaryDirectory(prefix="repeatability-") as scratch:
        for variant in VARIANTS:
            variant_path = Path(scratch) / f"{variant.variant_id}{variant.suffix}"
            variant.make(reference_path, variant_path)
            values[variant.variant_id] = _headline_values(variant_path, config)
    return {"entry_id": entry_id, "values": values}


def _percentile(values: Sequence[float], q: float) -> float:
    return float(np.percentile(np.asarray(values, dtype=float), q))


def summarize(entries: Sequence[Mapping[str, object]]) -> dict[str, dict[str, object]]:
    """Return absolute-delta statistics per metric, per variant and pooled.

    A delta is ``|variant - reference|`` for one entry and metric. Pairs where
    either side is unavailable are counted, not compared.
    """
    summary: dict[str, dict[str, object]] = {}
    for metric in HEADLINE_METRICS:
        pooled: list[float] = []
        per_variant: dict[str, dict[str, float | int]] = {}
        for variant in VARIANTS:
            deltas: list[float] = []
            unavailable = 0
            for entry in entries:
                values = entry["values"]
                assert isinstance(values, Mapping)
                reference = values["reference"][metric]
                measured = values[variant.variant_id][metric]
                if reference is None or measured is None:
                    unavailable += 1
                    continue
                deltas.append(abs(measured - reference))
            pooled.extend(deltas)
            per_variant[variant.variant_id] = _stats(deltas) | {"unavailable": unavailable}
        summary[metric] = {"variants": per_variant, "pooled": _stats(pooled)}
    return summary


def _stats(deltas: Sequence[float]) -> dict[str, float | int]:
    if not deltas:
        return {"n": 0}
    return {
        "n": len(deltas),
        "median": _percentile(deltas, 50),
        "p90": _percentile(deltas, 90),
        "p95": _percentile(deltas, 95),
        "max": max(deltas),
    }


def render_markdown(summary: Mapping[str, Mapping[str, object]]) -> str:
    """Render the summary as the tables quoted in the tolerance document."""
    lines: list[str] = []
    for metric, payload in summary.items():
        lines.extend(
            [
                f"### {metric}",
                "",
                "| Variant | n | median abs delta | p90 | p95 | max | unavailable |",
                "|---|---:|---:|---:|---:|---:|---:|",
            ]
        )
        variants = payload["variants"]
        assert isinstance(variants, Mapping)
        rows = [*variants.items(), ("all variants", payload["pooled"])]
        for name, stats in rows:
            assert isinstance(stats, Mapping)
            if not stats["n"]:
                lines.append(f"| {name} | 0 | | | | | {stats.get('unavailable', '')} |")
                continue
            lines.append(
                f"| {name} | {stats['n']} | {stats['median']:.2f} | {stats['p90']:.2f} "
                f"| {stats['p95']:.2f} | {stats['max']:.2f} | {stats.get('unavailable', '')} |"
            )
        lines.append("")
    return "\n".join(lines)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4, help="Parallel analysis processes.")
    parser.add_argument("--output", type=Path, help="Write per-entry values and summary JSON.")
    parser.add_argument(
        "--no-ceiling-search",
        action="store_true",
        help="Turn off the formant ceiling search to separate its effect from the codec's.",
    )
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    manifest = manifest_for_subset("public-seed", "all")
    references = sorted(normalize_manifest(manifest).items())
    config = AnalysisConfig(optimize_formant_ceiling=not args.no_ceiling_search)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        entries = list(
            pool.map(
                partial(measure_entry, config=config),
                [entry_id for entry_id, _ in references],
                [Path(path) for _, path in references],
            )
        )
    summary = summarize(entries)
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps({"entries": entries, "summary": summary}, indent=2, allow_nan=False) + "\n"
        )
    print(render_markdown(summary))


if __name__ == "__main__":
    main()
