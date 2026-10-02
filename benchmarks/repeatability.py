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
import hashlib
import json
import subprocess
import tempfile
import wave
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from functools import partial
from pathlib import Path
from typing import Any
from unittest.mock import patch

import numpy as np
import parselmouth

from benchmarks.controls import _mp3_transcode_with_bitrate, _sample_rate_variant
from benchmarks.corridor_survey import _selection_diagnostics
from benchmarks.download import _hash_file
from benchmarks.normalize import normalize_manifest
from benchmarks.reporting import environment_metadata, git_metadata, now_utc
from benchmarks.suites import manifest_for_subset
from vocal_analyzer.engine.analyzer import (
    AnalysisConfig,
    AnalysisWorkspace,
    prepare_analysis_workspace,
)
from vocal_analyzer.engine.audio import (
    AudioLoadError,
    AudioTooShortError,
    UnusableAudioError,
    load_audio,
)
from vocal_analyzer.engine.formant_analysis import (
    PreparedFormantAnalysis,
    _select_formant_analysis_corridor,
    is_formant_within_ceiling,
    prepare_formant_analysis,
)
from vocal_analyzer.engine.formants import extract_whole_recording_formants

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


DEFINITIONS = ("available-free", "f123-free", "available-origin", "f123-origin")


def definition_matrix(medians: Mapping[str, float | None]) -> dict[str, Any]:
    """Fit saved medians at true indices; origin fits use closed-open x=i-0.5."""
    result = {}
    for name in DEFINITIONS:
        required = (1, 2, 3) if name.startswith("f123") else (1, 2, 3, 4)
        support = [i for i in required if medians[f"f{i}"] is not None and medians[f"f{i}"] > 0]
        available = len(support) >= 3 and (len(support) == len(required) or required[-1] == 4)
        x = np.asarray(support, dtype=float) - 0.5
        coefficients = np.zeros(len(support))
        if available:
            coefficients = (
                x / np.dot(x, x)
                if name.endswith("origin")
                else ((x - x.mean()) / np.sum((x - x.mean()) ** 2))
            )
        value = sum(c * medians[f"f{i}"] for i, c in zip(support, coefficients, strict=True))
        result[name] = {
            "dispersion_hz": float(value) if available and value > 0 else None,
            "state": ("complete" if len(support) == len(required) else "reduced-support")
            if available and value > 0
            else "unavailable",
            "support": support,
            "coefficients": {f"f{i}": float(c) for i, c in zip(support, coefficients, strict=True)}
            if available
            else {},
        }
    return result


def _formant_values(
    workspace: AnalysisWorkspace, analysis: PreparedFormantAnalysis
) -> dict[str, Any]:
    whole = extract_whole_recording_formants(workspace.voiced_info, analysis=analysis)
    medians = {}
    counts = {}
    for index in range(1, 5):
        valid = [
            value
            for t in workspace.voiced_info.voiced_times
            if is_formant_within_ceiling(
                value := analysis.formant.get_value_at_time(index, t), analysis.formant_ceiling_hz
            )
        ]
        medians[f"f{index}"] = float(np.median(valid)) if valid else None
        counts[f"f{index}"] = len(valid)
    total = len(workspace.voiced_info.voiced_times)
    return {
        "ceiling_hz": analysis.formant_ceiling_hz,
        "medians_hz": medians,
        "canonical_medians_hz": {f"f{i}": getattr(whole, f"f{i}_median") for i in range(1, 5)},
        "formant_dispersion_hz": whole.formant_dispersion_hz,
        "voiced_frames": total,
        "total_pitch_frames": workspace.voiced_info.total_frames,
        "valid_frames": counts,
        "coverage": {key: count / total if total else 0.0 for key, count in counts.items()},
        "definitions": definition_matrix(medians),
    }


def _diagnose(path: Path, config: AnalysisConfig) -> tuple[dict[str, Any], AnalysisWorkspace]:
    selection = None

    def capture_selection(*args: Any, **kwargs: Any) -> Any:
        nonlocal selection
        selection = _select_formant_analysis_corridor(*args, **kwargs)
        return selection

    # Observe the production call instead of repeating its selection/fallback logic.
    with patch(
        "vocal_analyzer.engine.formant_analysis._select_formant_analysis_corridor",
        side_effect=capture_selection,
    ) as selector:
        workspace = prepare_analysis_workspace(load_audio(path), config, file_path=str(path))
    analysis = workspace.formant_analysis
    if analysis is None:
        raise UnusableAudioError("Sample rate is below the formant analysis minimum.")
    result = _formant_values(workspace, analysis)
    result.update(
        {
            "median_f0_hz": workspace.pitch_result.median,
            "expressiveness_st": workspace.pitch_result.std_dev_semitones,
            "audio_sha256": _hash_file(path, "sha256"),
            "input_sample_rate_hz": workspace.original_sound.sampling_frequency,
            "analysis_sample_rate_hz": workspace.sound.sampling_frequency,
            "interval_seconds": [0.0, workspace.original_sound.duration],
            "selection_state": "heuristic-disabled"
            if not config.optimize_formant_ceiling
            else "heuristic-insufficient-voicing"
            if not selector.called
            else "heuristic-search-failed"
            if selection is None
            else "corridor-plausible"
            if selection.plausible
            else "corridor-all-implausible",
            "selection": _selection_diagnostics(selection) if selection is not None else None,
        }
    )
    return result, workspace


def attribution(reference: Mapping[str, Any], variant: Mapping[str, Any]) -> dict[str, Any]:
    """Symmetric coefficient/value decomposition, including gained/lost support.

    Shared-formant movement uses mean coefficients; coefficient changes use
    mean values. Gained/lost terms belong entirely to support_change_hz.
    """
    a, b = reference["definitions"]["available-free"], variant["definitions"]["available-free"]
    if a["dispersion_hz"] is None or b["dispersion_hz"] is None:
        return {"state": "unavailable"}
    contributions = {}
    support_change = 0.0
    for key in set(a["coefficients"]) | set(b["coefficients"]):
        ca, cb = a["coefficients"].get(key, 0.0), b["coefficients"].get(key, 0.0)
        va, vb = reference["medians_hz"][key], variant["medians_hz"][key]
        if va is not None and vb is not None:
            contributions[key] = (ca + cb) * (vb - va) / 2
            support_change += (cb - ca) * (va + vb) / 2
        else:
            support_change += cb * (vb or 0.0) - ca * (va or 0.0)
    raw_delta = b["dispersion_hz"] - a["dispersion_hz"]
    ra, rb = reference["formant_dispersion_hz"], variant["formant_dispersion_hz"]
    return {
        "state": "complete",
        "formant_contributions_hz": contributions,
        "support_change_hz": support_change,
        "unrounded_delta_hz": raw_delta,
        "canonical_delta_hz": rb - ra if ra is not None and rb is not None else None,
        "rounding_residual_hz": rb - ra - raw_delta if ra is not None and rb is not None else None,
    }


def _crossed_ceilings(
    reference: dict[str, Any],
    variant: dict[str, Any],
    reference_workspace: AnalysisWorkspace,
    variant_workspace: AnalysisWorkspace,
) -> dict[str, Any]:
    measurements = []
    for workspace, ceiling in (
        (variant_workspace, reference["ceiling_hz"]),
        (reference_workspace, variant["ceiling_hz"]),
    ):
        try:
            analysis = prepare_formant_analysis(workspace.sound, max_formant=ceiling)
            measurements.append(_formant_values(workspace, analysis))
        except parselmouth.PraatError as exc:
            measurements.append(
                {"ceiling_hz": ceiling, "error_type": type(exc).__name__, "error": str(exc)}
            )
    vr, rv = measurements
    a, b, c, d = (
        None if "error_type" in row else row["definitions"]["available-free"]["dispersion_hz"]
        for row in (reference, vr, rv, variant)
    )
    return {
        "variant_at_reference_ceiling": vr,
        "reference_at_variant_ceiling": rv,
        "input_effect_hz": b - a if a is not None and b is not None else None,
        "selection_effect_hz": c - a if a is not None and c is not None else None,
        "interaction_hz": d - b - c + a if all(v is not None for v in (a, b, c, d)) else None,
    }


def measure_entry(entry_id: str, reference_path: Path, config: AnalysisConfig) -> dict[str, Any]:
    """Analyse every original transform, keeping per-variant acoustic failures."""
    values = {}
    failures = []
    try:
        reference, reference_workspace = _diagnose(reference_path, config)
    except (AudioLoadError, AudioTooShortError, UnusableAudioError, parselmouth.PraatError) as exc:
        return {
            "entry_id": entry_id,
            "values": {
                name: dict.fromkeys(HEADLINE_METRICS)
                for name in ("reference", *(v.variant_id for v in VARIANTS))
            },
            "failures": [
                {"variant_id": "reference", "error_type": type(exc).__name__, "error": str(exc)}
            ],
        }
    values["reference"] = reference
    with tempfile.TemporaryDirectory(prefix="repeatability-") as scratch:
        for variant in VARIANTS:
            variant_path = Path(scratch) / f"{variant.variant_id}{variant.suffix}"
            variant.make(reference_path, variant_path)
            try:
                measured, workspace = _diagnose(variant_path, config)
            except (
                AudioLoadError,
                AudioTooShortError,
                UnusableAudioError,
                parselmouth.PraatError,
            ) as exc:
                failures.append(
                    {
                        "variant_id": variant.variant_id,
                        "error_type": type(exc).__name__,
                        "error": str(exc),
                    }
                )
                values[variant.variant_id] = dict.fromkeys(HEADLINE_METRICS)
                continue
            values[variant.variant_id] = measured
            measured["attribution"] = attribution(reference, measured)
            if measured["ceiling_hz"] != reference["ceiling_hz"]:
                measured["crossed_ceilings"] = _crossed_ceilings(
                    reference, measured, reference_workspace, workspace
                )
    return {"entry_id": entry_id, "values": values, "failures": failures}


def joint_scaling(entry_id: str, reference_path: Path, config: AnalysisConfig) -> dict[str, Any]:
    """Change only PCM WAV sample-rate metadata; application preprocessing follows."""
    try:
        reference, _ = _diagnose(reference_path, config)
    except (AudioLoadError, AudioTooShortError, UnusableAudioError, parselmouth.PraatError) as exc:
        return {
            "entry_id": entry_id,
            "reference": None,
            "rows": [],
            "error_type": type(exc).__name__,
            "error": str(exc),
        }
    rows = []
    with wave.open(str(reference_path), "rb") as source:
        params = source.getparams()
        pcm = source.readframes(params.nframes)
    f0 = reference["median_f0_hz"]
    ratios = [0.9, 1.0, 1.1, 1.17]
    nearest = min((150.0, 180.0), key=lambda threshold: abs(f0 - threshold))
    ratios.extend([nearest * 0.99 / f0, nearest * 1.01 / f0])
    with tempfile.TemporaryDirectory(prefix="joint-scaling-") as scratch:
        for requested in ratios:
            rate = round(params.framerate * requested)
            scale = rate / params.framerate
            path = Path(scratch) / f"rate-{rate}.wav"
            with wave.open(str(path), "wb") as target:
                target.setparams(params._replace(framerate=rate))
                target.writeframes(pcm)
            row = {
                "requested_scale": requested,
                "actual_scale": scale,
                "sample_rate_hz": rate,
                "mapped_reference_interval_seconds": [0.0, params.nframes / rate],
                "expected_f0_hz": f0 * scale,
                "expected_threshold_crossings_hz": [
                    t for t in (150, 180) if (f0 < t) != (f0 * scale < t)
                ],
            }
            rows.append(row)
            try:
                measured, _ = _diagnose(path, config)
            except (
                AudioLoadError,
                AudioTooShortError,
                UnusableAudioError,
                parselmouth.PraatError,
            ) as exc:
                row.update(
                    {"measured": None, "error_type": type(exc).__name__, "error": str(exc)}
                )
                continue
            residuals = {}
            for name in DEFINITIONS:
                a, b = reference["definitions"][name], measured["definitions"][name]
                comparable = (
                    a["support"] == b["support"]
                    and a["dispersion_hz"] is not None
                    and b["dispersion_hz"] is not None
                )
                residuals[name] = {
                    "state": "comparable" if comparable else "unavailable-or-support-changed",
                    "expected_hz": a["dispersion_hz"] * scale if comparable else None,
                    "error_hz": b["dispersion_hz"] - a["dispersion_hz"] * scale
                    if comparable
                    else None,
                }
            row.update(
                {
                    "heuristic_threshold_crossings_hz": [
                        t for t in (150, 180) if (f0 < t) != (measured["median_f0_hz"] < t)
                    ],
                    "measured": measured,
                    "definition_residuals": residuals,
                }
            )
    return {
        "entry_id": entry_id,
        "reference": reference,
        "rows": rows,
        "pcm_sha256": hashlib.sha256(pcm).hexdigest(),
        "source_sample_rate_hz": params.framerate,
        "frames": params.nframes,
        "construction": "identical PCM bytes, integer WAV sample-rate reinterpretation",
        "analysis": "whole mapped duration; default application preprocessing and pitch grid",
    }


def summarize_diagnostics(entries: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Summarize paired movement and definition bias against the current raw fit."""
    summary = {}
    for name in DEFINITIONS:
        variants = {}
        for variant in VARIANTS:
            deltas, biases, supports = [], [], {}
            unavailable = 0
            for entry in entries:
                ref, row = entry["values"]["reference"], entry["values"][variant.variant_id]
                a = ref.get("definitions", {}).get(name)
                b = row.get("definitions", {}).get(name)
                if (
                    a is None
                    or b is None
                    or a["dispersion_hz"] is None
                    or b["dispersion_hz"] is None
                ):
                    unavailable += 1
                    continue
                deltas.append(b["dispersion_hz"] - a["dispersion_hz"])
                current = row["definitions"]["available-free"]["dispersion_hz"]
                if current is not None:
                    biases.append(b["dispersion_hz"] - current)
                key = ",".join(map(str, b["support"]))
                supports[key] = supports.get(key, 0) + 1
            variants[variant.variant_id] = {
                "absolute_delta_hz": _stats([abs(d) for d in deltas]),
                "mean_signed_delta_hz": float(np.mean(deltas)) if deltas else None,
                "mean_bias_from_current_definition_hz": float(np.mean(biases)) if biases else None,
                "unavailable_pairs": unavailable,
                "support_counts": supports,
            }
        summary[name] = variants
    effects: dict[str, list[float]] = {}
    switches = 0
    for entry in entries:
        for variant in VARIANTS:
            row = entry["values"][variant.variant_id]
            contribution = row.get("attribution", {})
            for key, value in contribution.get("formant_contributions_hz", {}).items():
                effects.setdefault(key, []).append(value)
            for key in ("support_change_hz", "rounding_residual_hz"):
                if contribution.get(key) is not None:
                    effects.setdefault(key, []).append(contribution[key])
            if "crossed_ceilings" in row:
                switches += 1
                for key in ("input_effect_hz", "selection_effect_hz", "interaction_hz"):
                    value = row["crossed_ceilings"][key]
                    if value is not None:
                        effects.setdefault(key, []).append(value)
    return {
        "definitions": summary,
        "ceiling_switch_pairs": switches,
        "attribution": {
            key: {
                "absolute_hz": _stats([abs(v) for v in values]),
                "mean_signed_hz": float(np.mean(values)),
            }
            for key, values in effects.items()
        },
    }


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
    parser.add_argument(
        "--joint-scale-entry",
        action="append",
        default=[],
        help="Entry to include in the small exact joint-scaling diagnostic.",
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
    by_id = {entry.entry_id: entry for entry in manifest.entries}
    for entry in entries:
        source = by_id[entry["entry_id"]]
        entry.update({"speaker_id": source.speaker_id, "dataset": source.dataset})
    summary = summarize(entries)
    paths = dict(references)
    joint = [
        joint_scaling(entry_id, Path(paths[entry_id]), config)
        for entry_id in args.joint_scale_entry
    ]
    metadata = {
        "generated_at": now_utc().isoformat(),
        "git": git_metadata(),
        "environment": environment_metadata() | {"numpy_version": np.__version__},
        "analysis_config": asdict(config),
        "manifest": {
            "name": manifest.name,
            "version": manifest.version,
            "entries": len(entries),
            "speakers": len({e.speaker_id for e in manifest.entries}),
        },
        "decoder": f"Praat {parselmouth.PRAAT_VERSION} via Parselmouth",
        "ffmpeg": subprocess.run(
            ["ffmpeg", "-version"], check=True, capture_output=True, text=True
        ).stdout.splitlines()[0],
        "configuration_scope": (
            "committed AnalysisConfig defaults; deployed configuration unmeasured"
        ),
        "source_sha256": {
            str(path): _hash_file(path, "sha256")
            for path in map(
                Path,
                (
                    "benchmarks/repeatability.py",
                    "benchmarks/controls.py",
                    "benchmarks/normalize.py",
                    "src/vocal_analyzer/engine/formants.py",
                    "src/vocal_analyzer/engine/formant_analysis.py",
                    "uv.lock",
                ),
            )
        },
    }
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(
                {
                    "metadata": metadata,
                    "entries": entries,
                    "summary": summary,
                    "diagnostics_summary": summarize_diagnostics(entries),
                    "joint_scaling": joint,
                },
                indent=2,
                allow_nan=False,
            )
            + "\n"
        )
    print(render_markdown(summary))


if __name__ == "__main__":
    main()
