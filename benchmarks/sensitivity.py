"""Execute a reviewed, frozen sensitivity registry; write reference and native lane evidence."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import inspect
import json
import platform
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from functools import partial
from pathlib import Path
from typing import Any

import klattwerk
import klattwerk_analysis
import numpy as np
import parselmouth
import scipy
from scipy.signal import welch

from benchmarks.download import _hash_file
from benchmarks.manifest_sensitivity import registered_manifest, row_anchor
from benchmarks.normalize import TARGET_PEAK, TARGET_SAMPLE_RATE, normalize_entry
from benchmarks.repeatability import _diagnose, definition_matrix
from benchmarks.reporting import environment_metadata, git_metadata, write_json
from benchmarks.sensitivity_report import summarize
from benchmarks.validation.klattwerk_anchors import (
    anchors,
    build_spec,
    materialize_entry,
)
from benchmarks.validation.klattwerk_reference import (
    CHECKER_CONFIG,
    crop_diagnostics,
    filter_diagnostics,
)
from benchmarks.validation.synthetic_formants import provenance_path
from vocal_analyzer.engine.analyzer import AnalysisConfig


def executable_identity() -> dict[str, Any]:
    """Inventory source/config/runtime before measurement for the externally published registry."""
    from klattwerk.model.resample import _ARTIFACT_DIR
    from klattwerk.spec.schema import _SCHEMA_DIR

    root = Path(__file__).resolve().parent.parent
    local = [
        *root.joinpath("benchmarks").rglob("*.py"),
        *root.joinpath("src").rglob("*.py"),
        root / "uv.lock",
        root / "pyproject.toml",
    ]
    packages = {}
    for module in (klattwerk, klattwerk_analysis):
        directory = Path(module.__file__).parent
        packages[module.__name__] = {
            str(p.relative_to(directory)): _hash_file(p, "sha256")
            for p in sorted(directory.rglob("*.py"))
        }
    return {
        "git": git_metadata(),
        "python_executable": {
            "path": str(Path(sys.executable).resolve()),
            "sha256": _hash_file(Path(sys.executable).resolve(), "sha256"),
        },
        "dependency_records_sha256": {
            d.metadata["Name"]: hashlib.sha256(record.encode()).hexdigest()
            if (record := d.read_text("RECORD")) is not None
            else None
            for d in importlib.metadata.distributions()
        },
        "environment": environment_metadata(),
        "architecture": platform.machine(),
        "numpy": np.__version__,
        "scipy": scipy.__version__,
        "praat": parselmouth.PRAAT_VERSION,
        "dependencies": dict(
            sorted((d.metadata["Name"], d.version) for d in importlib.metadata.distributions())
        ),
        "source_sha256": {str(p.relative_to(root)): _hash_file(p, "sha256") for p in sorted(local)},
        "instrument_source_sha256": packages,
        "instrument_resource_sha256": {
            name: {
                str(path.relative_to(directory)): _hash_file(path, "sha256")
                for path in sorted(directory.rglob("*"))
                if path.is_file()
            }
            for name, directory in (("schemas", _SCHEMA_DIR), ("decimator", _ARTIFACT_DIR))
        },
        "analysis_configs": {
            f"current-native-{label}": asdict(AnalysisConfig(optimize_formant_ceiling=on))
            for label, on in (("on", True), ("off", False))
        },
        "checker_config": {
            **CHECKER_CONFIG,
            "resampling_target_hz": 2 * CHECKER_CONFIG["ceiling_hz"],
            "lpc_order": klattwerk_analysis.estimate_formants(
                np.array([]), TARGET_SAMPLE_RATE, **CHECKER_CONFIG
            ).details["lpc_order"],
        },
        "waveform_spectrum": {
            "welch_signature": str(inspect.signature(welch)),
            "window": "periodic Hann",
            "nperseg": 2048,
            "noverlap": 1024,
            "nfft": 2048,
            "detrend": "constant",
            "return_onesided": True,
            "scaling": "density",
            "average": "mean",
            "f0_hz": None,
            "smoothing_half_bins": 2,
            "subtract_crop_mean": True,
        },
        "normalization": {
            "rate_hz": TARGET_SAMPLE_RATE,
            "format": "PCM_16",
            "resampling_precision": 50,
            "peak_rule": f"scale to {TARGET_PEAK} only when absolute peak >= {TARGET_PEAK}",
        },
    }


def verify_saved_input(record: dict[str, Any]) -> None:
    """Refuse altered historical WAVs/sidecars/evidence without repairing or rewriting them."""
    for key in ("raw", "normalized"):
        path = Path(record[f"{key}_path"])
        if _hash_file(path, "sha256") != record[f"{key}_sha256"]:
            raise ValueError(f"Saved {key} input hash mismatch: {record['entry_id']}")
        provenance = provenance_path(path)
        if _hash_file(provenance, "sha256") != record[f"{key}_provenance_sha256"]:
            raise ValueError(f"Saved {key} provenance hash mismatch: {record['entry_id']}")
        payload = json.loads(provenance.read_text())
        saved = payload["audio"]["sha256"] if key == "raw" else payload["normalization"]["sha256"]
        if saved != record[f"{key}_sha256"]:
            raise ValueError(f"Saved {key} provenance does not identify input")
    for evidence in record["historical_evidence"]:
        if _hash_file(Path(evidence["path"]), "sha256") != evidence["sha256"]:
            raise ValueError("Historical evidence hash mismatch")


def measure_row(
    item: dict[str, Any], output: Path, manifest: Any, filters: dict[str, Any]
) -> dict[str, Any]:
    """Keep every registered row and each failed stage while continuing other rows/lanes."""
    from klattwerk.spec.canonical import resolved_document, spec_sha256

    row = {
        **item,
        "values": {"current-native-on": None, "current-native-off": None}
        if item["population"] == "development"
        else {},
        "failures": {},
        "qualification": {},
        "acoustic_identification_uncertainty_hz": None,
        "uncertainty_status": "unavailable",
        "qualification_status": ["unresolved"] * 5,
        "upstream_acoustic_scope": {
            "strict": ["f1", "f2", "f3"],
            "diagnostic": ["f4"],
            "outside": ["f5"],
        },
        "window_match": False,
        "application_interval_seconds": [0.0, 1.2],
        "reference_interval_seconds": [0.2, 1.0],
    }
    row_dir = output / "rows" / row["entry_id"]
    row_dir.mkdir(parents=True, exist_ok=True)
    filter_record = filters[row["spec_sha256"]]
    if "error_type" in filter_record:
        row["failures"]["filter"] = filter_record
    else:
        row["qualification"]["filter"] = filter_record
    if row.get("repeat_render"):
        row["identity"] = {"entry_id": row["entry_id"], "equal": None, "state": "unavailable"}
    if row["population"] == "development":
        anchor = row_anchor(row)
        entry = next(e for e in manifest.entries if e.entry_id == row["entry_id"])
        raw = output / "raw" / entry.source_name
        try:
            materialize_entry(
                manifest.archive(entry.archive_key), entry, raw, force=True, anchor=anchor
            )
            provenance = json.loads(provenance_path(raw).read_text())
            if spec_sha256(provenance["spec"]) != row["spec_sha256"]:
                raise ValueError("Rendered spec differs from registration")
            normalized = normalize_entry(manifest, entry, raw)
            row.update(
                {
                    "raw_path": str(raw),
                    "raw_sha256": _hash_file(raw, "sha256"),
                    "normalized_path": str(normalized),
                    "normalized_sha256": _hash_file(normalized, "sha256"),
                    "raw_provenance_sha256": _hash_file(provenance_path(raw), "sha256"),
                    "normalized_provenance_sha256": _hash_file(
                        provenance_path(normalized), "sha256"
                    ),
                }
            )
        except Exception as exc:
            # Row failure retention is part of the registered measurement protocol.
            row["failures"]["materialization"] = {
                "error_type": type(exc).__name__,
                "error": str(exc),
            }
            write_json(row_dir / "row.json", row)
            return row
        if row["repeat_render"]:
            try:
                repeat = row_dir / "identity.wav"
                materialize_entry(
                    manifest.archive(entry.archive_key), entry, repeat, force=True, anchor=anchor
                )
                repeated = json.loads(provenance_path(repeat).read_text())
                spec_equal = resolved_document(provenance["spec"]) == resolved_document(
                    repeated["spec"]
                )
                wav_equal = raw.read_bytes() == repeat.read_bytes()
                row["identity"] = {
                    "entry_id": row["entry_id"],
                    "state": "available",
                    "spec_equal": spec_equal,
                    "wav_equal": wav_equal,
                    "equal": spec_equal and wav_equal,
                    "primary_sha256": row["raw_sha256"],
                    "repeat_sha256": _hash_file(repeat, "sha256"),
                    "primary_spec_sha256": spec_sha256(provenance["spec"]),
                    "repeat_spec_sha256": spec_sha256(repeated["spec"]),
                }
            except Exception as exc:
                row["failures"]["identity"] = {"error_type": type(exc).__name__, "error": str(exc)}
    else:
        try:
            verify_saved_input(row)
            raw, normalized = Path(row["raw_path"]), Path(row["normalized_path"])
            provenance = json.loads(provenance_path(raw).read_text())
            if spec_sha256(provenance["spec"]) != row["spec_sha256"]:
                raise ValueError("Saved anchor spec differs from declared catalogue")
        except Exception as exc:
            row["failures"]["saved_input"] = {"error_type": type(exc).__name__, "error": str(exc)}
            write_json(row_dir / "row.json", row)
            return row
    sections = row["resolved_spec"]["tract"]["oral_formants"]
    poles = [s["frequency_hz"]["points"][0][1] for s in sections]
    crops = {}
    for version, path in (("raw", raw), ("normalized", normalized)):
        try:
            crops[version] = crop_diagnostics(path, version, poles)
            json.dumps(crops[version], allow_nan=False)
            file = row_dir / f"{version}-reference.json"
            write_json(file, crops[version])
            row["qualification"][version] = {
                "path": str(file),
                "sha256": _hash_file(file, "sha256"),
                "status": crops[version]["checker"]["status"],
                "slot_statuses": [s["status"] for s in crops[version]["checker"]["frequencies"]],
                "nominal_slot_signed_error_hz": crops[version]["nominal_slot_signed_error_hz"],
            }
        except Exception as exc:
            row["failures"][version] = {"error_type": type(exc).__name__, "error": str(exc)}
    row["normalized_minus_raw_slot_hz"] = (
        [
            b["value"] - a["value"] if a["value"] is not None and b["value"] is not None else None
            for a, b in zip(
                crops["raw"]["checker"]["frequencies"],
                crops["normalized"]["checker"]["frequencies"],
                strict=True,
            )
        ]
        if len(crops) == 2
        else [None] * 5
    )
    row["acoustic_identification_uncertainty_hz"] = None
    row["uncertainty_status"] = "unavailable"
    row["qualification_status"] = ["unresolved"] * 5
    if row["population"] == "development":
        for label, on in (("on", True), ("off", False)):
            lane = f"current-native-{label}"
            row["values"][lane] = None
            try:
                measured, _ = _diagnose(normalized, AnalysisConfig(optimize_formant_ceiling=on))
                measured.update(
                    {
                        "confidence": None,
                        "confidence_status": "not-exposed",
                        "status": "available",
                        "window_match": False,
                    }
                )
                row["values"][lane] = measured
            except Exception as exc:
                row["failures"][lane] = {"error_type": type(exc).__name__, "error": str(exc)}
    add_nominal_errors(row)
    write_json(row_dir / "row.json", row)
    return row


def add_nominal_errors(row: dict[str, Any]) -> None:
    """Attach nominal targets while retaining the unresolved independent accuracy fields."""
    poles = [
        s["frequency_hz"]["points"][0][1] for s in row["resolved_spec"]["tract"]["oral_formants"]
    ]
    targets = dict(zip(("f1", "f2", "f3", "f4"), poles[:4], strict=True))
    for measurement in row["values"].values():
        if measurement is None:
            continue
        measurement["definitions"] = definition_matrix(measurement["medians_hz"])
        measurement["nominal_errors_hz"] = {
            key: value - targets[key] if value is not None else None
            for key, value in measurement["medians_hz"].items()
        }
        measurement["nominal_definition_targets"] = definition_matrix(targets)
        matched_targets = definition_matrix(
            {
                key: target if measurement["medians_hz"][key] is not None else None
                for key, target in targets.items()
            }
        )
        measurement["nominal_targets_at_observed_support"] = matched_targets
        measurement["nominal_definition_errors_hz"] = {
            name: definition["dispersion_hz"] - matched_targets[name]["dispersion_hz"]
            if definition["dispersion_hz"] is not None
            and matched_targets[name]["dispersion_hz"] is not None
            else None
            for name, definition in measurement["definitions"].items()
        }
        measurement["qualified_definition_errors_hz"] = dict.fromkeys(measurement["definitions"])
        measurement["qualified_target_errors_hz"] = dict.fromkeys(targets)
        measurement["original_anchor_proposals"] = {
            key: {
                "absolute_criterion_hz": criterion,
                "within_proposal": abs(measurement["nominal_errors_hz"][key]) <= criterion
                if measurement["nominal_errors_hz"][key] is not None
                else None,
            }
            for key, criterion in zip(("f1", "f2", "f3"), (80, 120, 150), strict=True)
        }


def external_lane_inventory(registry: dict[str, Any]) -> dict[str, Any]:
    """Read the expected external lanes and runtime availability from the frozen registry."""
    lanes = registry["external_lanes"]
    if not isinstance(lanes, dict) or not lanes:
        raise ValueError("Registry must declare a nonempty external lane inventory")
    for lane, record in lanes.items():
        if (
            not lane
            or lane in {"current-native-on", "current-native-off"}
            or record["status"] not in {"available", "unavailable"}
            or (record["status"] == "unavailable" and not record.get("reason"))
        ):
            raise ValueError(f"Invalid frozen external lane: {lane}")
    return lanes


def merge_external(
    entries: list[dict[str, Any]], external: dict[str, Any], inventory: dict[str, Any]
) -> None:
    """Join every declared lane to each exact input, retaining explicit unavailable results."""
    declared = external["metadata"]["analysis_lanes"]
    lanes = set(declared)
    if (
        not isinstance(declared, list)
        or not lanes
        or len(lanes) != len(declared)
        or not lanes <= inventory.keys()
    ):
        raise ValueError("External metadata declares missing, duplicate or unknown lanes")
    rows = {r["entry_id"]: r for r in entries if r["population"] == "development"}
    if len(external["entries"]) != len(rows) or {r["entry_id"] for r in external["entries"]} != set(
        rows
    ):
        raise ValueError("External lane must retain every development row exactly once")
    for result in external["entries"]:
        row = rows[result["entry_id"]]
        if set(result["values"]) != lanes:
            raise ValueError("Every external row must contain every declared lane")
        if lanes & row["values"].keys():
            raise ValueError("Duplicate external lane")
        missing = {lane for lane, measured in result["values"].items() if measured is None}
        if set(result["failures"]) != missing or any(
            not failure.get("error_type") or not failure.get("error")
            for failure in result["failures"].values()
        ):
            raise ValueError("Every null external lane must have an explicit failure")
        for lane, measured in result["values"].items():
            if inventory[lane]["status"] == "unavailable" and measured is not None:
                raise ValueError(f"Frozen unavailable lane has a measurement: {lane}")
            if measured is not None and measured["audio_sha256"] != row["normalized_sha256"]:
                raise ValueError("External lane analyzed a different input")
    for result in external["entries"]:
        row = rows[result["entry_id"]]
        row["values"].update(result["values"])
        row["failures"].update(result["failures"])
        add_nominal_errors(row)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--identity", type=Path, help="Write pre-run executable inventory only.")
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--anchor-inputs", type=Path)
    parser.add_argument("--registry", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument(
        "--report-from", type=Path, help="Summarize saved results without measurement."
    )
    parser.add_argument("--external-lanes", type=Path, action="append", default=[])
    args = parser.parse_args()
    if args.identity:
        write_json(args.identity, executable_identity())
        return
    if args.output is None:
        parser.error("--output is required for measurement or reporting")
    if args.output.exists():
        raise FileExistsError("Use a new output directory for each frozen execution")
    if args.report_from:
        result = json.loads(args.report_from.read_text())
    else:
        if not all((args.plan, args.anchor_inputs, args.registry)):
            parser.error("measurement requires --plan, --anchor-inputs and a published --registry")
        registry = json.loads(args.registry.read_text())
        if (
            not registry["published_review"]
            or registry["identity"] != executable_identity()
            or registry["plan_sha256"] != _hash_file(args.plan, "sha256")
            or registry["anchor_inputs_sha256"] != _hash_file(args.anchor_inputs, "sha256")
        ):
            raise ValueError(
                "Executable/configuration/input identity differs from published registry"
            )
        external_lane_inventory(registry)
        manifest, planned = registered_manifest(args.plan)
        existing = json.loads(args.anchor_inputs.read_text())["rows"]
        catalogue = {a.entry_id: a for a in anchors()}
        if len(existing) != 96 or {r["entry_id"] for r in existing} != set(catalogue):
            raise ValueError("Anchor input index must retain all 96 saved anchors exactly once")
        from klattwerk.spec.canonical import resolved_document, spec_sha256

        inputs = []
        for saved in existing:
            anchor = catalogue[saved["entry_id"]]
            document = build_spec(anchor)
            inputs.append(
                {
                    **saved,
                    "population": "existing-anchor",
                    "f0_hz": anchor.f0_hz,
                    "safe_domain": anchor.safe_domain,
                    "family": f"existing-{anchor.tract}-{anchor.vowel}",
                    "spec_sha256": spec_sha256(document),
                    "resolved_spec": resolved_document(document),
                }
            )
        inputs += [{**row, "entry_id": row["id"], "population": "development"} for row in planned]
        args.output.mkdir(parents=True)
        write_json(args.output / "registry.json", registry)
        filters = {}
        for item in inputs:
            digest = item["spec_sha256"]
            if digest in filters:
                continue
            sections = item["resolved_spec"]["tract"]["oral_formants"]
            try:
                reference = filter_diagnostics(
                    [s["frequency_hz"]["points"][0][1] for s in sections],
                    [s["bandwidth_hz"]["points"][0][1] for s in sections],
                    item["f0_hz"],
                )
                path = args.output / "filters" / f"{digest}.json"
                write_json(path, reference)
                filters[digest] = {"path": str(path), "sha256": _hash_file(path, "sha256")}
            except Exception as exc:
                filters[digest] = {"error_type": type(exc).__name__, "error": str(exc)}
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            entries = list(
                pool.map(
                    partial(measure_row, output=args.output, manifest=manifest, filters=filters),
                    inputs,
                )
            )
        result = {
            "metadata": {
                "registry": registry,
                "registry_sha256": _hash_file(args.registry, "sha256"),
            },
            "entries": entries,
        }
        write_json(
            args.output / "inputs.json",
            {
                "rows": [
                    {
                        key: row.get(key)
                        for key in ("entry_id", "normalized_path", "normalized_sha256")
                    }
                    for row in entries
                    if row["population"] == "development"
                ]
            },
        )
    inventory = external_lane_inventory(result["metadata"]["registry"])
    for path in args.external_lanes:
        external = json.loads(path.read_text())
        merge_external(result["entries"], external, inventory)
        result["metadata"].setdefault("external_lanes", []).append(
            {
                "path": str(path),
                "sha256": _hash_file(path, "sha256"),
                "metadata": external["metadata"],
            }
        )
    if args.report_from or args.external_lanes:
        for row in result["entries"]:
            if row["population"] == "development" and not inventory.keys() <= row["values"].keys():
                raise ValueError("Report is missing registered external lanes")
    result["summary"] = summarize(result["entries"])
    write_json(args.output / "results.json", result)


if __name__ == "__main__":
    main()
