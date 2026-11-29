"""Audit registry-pinned benchmark baseline bundles."""

from __future__ import annotations

import argparse
import json
import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, cast

from benchmarks.compare import (
    ARTIFACT_DIR_PLACEHOLDER,
    MACHINE_PLACEHOLDER,
    BaselineProvenanceError,
    validate_blessing_metadata,
)
from benchmarks.suites import parse_registry_key
from vocal_analyzer.benchmark_reader.baselines import REGISTRY_PATH, corridor_from_metadata_dir
from vocal_analyzer.benchmark_reader.paths import PUBLIC_BASELINES_DIR

# Committed baseline bundles are redistributed (including in the published
# wheel), so they must never carry developer-local provenance. These guard
# against the two leak shapes seen in practice: absolute home paths and the
# rendered host-name line.
_LOCAL_PATH_PATTERN = re.compile(r"/(?:Users|home)/")
_MACHINE_LINE_PATTERN = re.compile(r"(?im)^\s*-?\s*machine:\s*(?P<value>.+?)\s*$")

# Registry keys a release must pin. Every other key present in the registry
# (a `<suite>:corridor-on` leg, for example) is audited too.
REQUIRED_REGISTRY_KEYS: tuple[str, ...] = (
    "gold-standard",
    "pvqd-pilot",
    "public-seed",
    "sustained-vowel",
)
REQUIRED_BASELINE_ARTIFACTS: tuple[str, ...] = (
    "metadata.json",
    "results.json",
    "failures.json",
    "comparison.json",
    "summary.md",
    "validation-report.json",
    "validation-report.md",
)


class BaselineAuditError(ValueError):
    """Raised when a registry-pinned baseline bundle violates policy."""


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text())
    except FileNotFoundError as exc:
        raise BaselineAuditError(f"Missing required baseline artifact: {path}") from exc
    except json.JSONDecodeError as exc:
        raise BaselineAuditError(f"Invalid JSON in baseline artifact: {path}") from exc
    except UnicodeDecodeError as exc:
        raise BaselineAuditError(f"Invalid text encoding in baseline artifact: {path}") from exc
    except OSError as exc:
        raise BaselineAuditError(f"Unable to read baseline artifact: {path}") from exc


def _read_registry(path: Path) -> Mapping[str, str]:
    payload = _read_json(path)
    if not isinstance(payload, dict):
        raise BaselineAuditError(f"Baseline registry {path} must contain a JSON object.")
    registry: dict[str, str] = {}
    for suite, baseline_name in payload.items():
        if not isinstance(suite, str) or not suite:
            raise BaselineAuditError(f"Baseline registry {path} contains an invalid suite key.")
        if not isinstance(baseline_name, str) or not baseline_name:
            raise BaselineAuditError(
                f"Baseline registry {path} value for {suite!r} must be a non-empty string."
            )
        registry[suite] = baseline_name
    return registry


def _assert_required_artifacts(bundle_dir: Path) -> None:
    missing = [
        artifact
        for artifact in REQUIRED_BASELINE_ARTIFACTS
        if not (bundle_dir / artifact).is_file()
    ]
    if missing:
        joined = ", ".join(missing)
        raise BaselineAuditError(f"{bundle_dir} is missing required artifact(s): {joined}")


def _assert_sanitized_provenance(path: Path) -> None:
    """Reject any committed bundle file that leaks a local path or host name."""
    text = path.read_text()
    if _LOCAL_PATH_PATTERN.search(text):
        raise BaselineAuditError(
            f"{path} leaks a developer-local absolute path; baseline provenance "
            f"must be sanitized before committing."
        )
    for match in _MACHINE_LINE_PATTERN.finditer(text):
        if match.group("value") != MACHINE_PLACEHOLDER:
            raise BaselineAuditError(
                f"{path} leaks a host identifier ({match.group(0).strip()!r}); "
                f"baseline provenance must be sanitized before committing."
            )


def _audit_metadata(path: Path, *, suite_name: str, corridor: str, registry_key: str) -> None:
    metadata = _read_json(path)
    if not isinstance(metadata, dict):
        raise BaselineAuditError(f"{path} must contain a JSON object.")
    if metadata.get("suite") != suite_name:
        raise BaselineAuditError(
            f"{path} suite {metadata.get('suite')!r} does not match registry suite {suite_name!r}."
        )
    if metadata.get("subset") != "all":
        raise BaselineAuditError(f"{path} must be an all-subset baseline bundle.")
    try:
        recorded_corridor = corridor_from_metadata_dir(path.parent)
    except ValueError as exc:
        raise BaselineAuditError(str(exc)) from exc
    if recorded_corridor != corridor:
        raise BaselineAuditError(
            f"{path} is a corridor-{recorded_corridor} bundle but registry key "
            f"{registry_key!r} names the corridor-{corridor} leg."
        )
    if metadata.get("artifact_dir") != ARTIFACT_DIR_PLACEHOLDER:
        raise BaselineAuditError(f"{path} must sanitize artifact_dir.")
    environment = metadata.get("environment")
    if isinstance(environment, Mapping) and environment.get("machine") not in (
        None,
        MACHINE_PLACEHOLDER,
    ):
        raise BaselineAuditError(f"{path} must sanitize environment.machine (host identifier).")
    try:
        validate_blessing_metadata(
            cast(Mapping[str, object], metadata),
            suite_name=suite_name,
            allow_dirty_private_local=False,
        )
    except BaselineProvenanceError as exc:
        raise BaselineAuditError(f"{path} has invalid git provenance: {exc}") from exc


def _audit_results(path: Path) -> None:
    rows = _read_json(path)
    if not isinstance(rows, list) or not rows:
        raise BaselineAuditError(f"{path} must contain a non-empty JSON array.")
    for index, row in enumerate(rows):
        if not isinstance(row, Mapping) or not isinstance(row.get("entry_id"), str):
            raise BaselineAuditError(f"{path} row {index} must contain a string entry_id.")


def _audit_failures(path: Path) -> None:
    failures = _read_json(path)
    if not isinstance(failures, list):
        raise BaselineAuditError(f"{path} must contain a JSON array.")
    if failures:
        raise BaselineAuditError(f"{path} must be an empty JSON array for a blessed baseline.")


def _audit_comparison(path: Path) -> None:
    comparison = _read_json(path)
    if not isinstance(comparison, dict):
        raise BaselineAuditError(f"{path} must contain a JSON object.")
    baseline_name = comparison.get("baseline_name")
    if not isinstance(baseline_name, str) or not baseline_name:
        raise BaselineAuditError(f"{path} must record the compared baseline_name.")
    run_dir = comparison.get("run_dir")
    if not isinstance(run_dir, str) or not run_dir:
        raise BaselineAuditError(f"{path} must record the compared run_dir.")
    if Path(run_dir).is_absolute():
        raise BaselineAuditError(f"{path} run_dir must be relative, not absolute.")
    if comparison.get("passed") is not True:
        raise BaselineAuditError(f"{path} must record a passing baseline comparison.")
    if comparison.get("failures") != []:
        raise BaselineAuditError(f"{path} must not contain comparison failures.")
    warnings = comparison.get("warnings")
    if not isinstance(warnings, list):
        raise BaselineAuditError(f"{path} warnings must contain a JSON array.")
    summary = comparison.get("summary")
    if not isinstance(summary, Mapping):
        raise BaselineAuditError(f"{path} must contain a comparison summary object.")
    failure_count = summary.get("failure_count")
    warning_count = summary.get("warning_count")
    if isinstance(failure_count, bool) or failure_count != 0:
        raise BaselineAuditError(f"{path} summary must record zero failures.")
    if isinstance(warning_count, bool) or not isinstance(warning_count, int):
        raise BaselineAuditError(f"{path} summary warning_count must be an integer.")
    if warning_count != len(warnings):
        raise BaselineAuditError(
            f"{path} summary warning_count must match the warnings array length."
        )
    total_files = comparison.get("total_files")
    if isinstance(total_files, bool) or not isinstance(total_files, int) or total_files <= 0:
        raise BaselineAuditError(f"{path} must record a positive total_files count.")


def _audit_validation_report(path: Path, *, suite_name: str) -> None:
    report = _read_json(path)
    if not isinstance(report, dict):
        raise BaselineAuditError(f"{path} must contain a JSON object.")
    if report.get("schema_version") != "validation-report-v2":
        raise BaselineAuditError(f"{path} must use validation-report-v2.")
    run_dir = report.get("run_dir")
    if not isinstance(run_dir, str) or not run_dir:
        raise BaselineAuditError(f"{path} must record the validation report run_dir.")
    if Path(run_dir).is_absolute():
        raise BaselineAuditError(f"{path} run_dir must be relative, not absolute.")
    run_metadata = report.get("run_metadata")
    if not isinstance(run_metadata, Mapping) or run_metadata.get("suite") != suite_name:
        raise BaselineAuditError(f"{path} run_metadata.suite must match {suite_name!r}.")
    if run_metadata.get("artifact_dir") not in (None, ARTIFACT_DIR_PLACEHOLDER):
        raise BaselineAuditError(f"{path} must sanitize run_metadata.artifact_dir.")
    environment = run_metadata.get("environment")
    if isinstance(environment, Mapping) and environment.get("machine") not in (
        None,
        MACHINE_PLACEHOLDER,
    ):
        raise BaselineAuditError(
            f"{path} must sanitize run_metadata.environment.machine (host identifier)."
        )


def _audit_markdown(path: Path) -> None:
    if not path.read_text().strip():
        raise BaselineAuditError(f"{path} must not be empty.")


def audit_registry_baselines(
    *,
    registry_path: Path = REGISTRY_PATH,
    baseline_root: Path = PUBLIC_BASELINES_DIR,
    required_keys: Iterable[str] = REQUIRED_REGISTRY_KEYS,
) -> None:
    """Validate release-grade artifacts for every registry-pinned baseline bundle."""
    registry = _read_registry(registry_path)
    for key in required_keys:
        if key not in registry:
            raise BaselineAuditError(
                f"Baseline registry {registry_path} is missing required key {key!r}."
            )
    for key, baseline_name in sorted(registry.items()):
        try:
            suite_name, corridor = parse_registry_key(key)
        except ValueError as exc:
            raise BaselineAuditError(
                f"Baseline registry {registry_path} key {key!r} is not a known suite, "
                f"optionally suffixed with ':corridor-on'."
            ) from exc
        bundle_dir = baseline_root / baseline_name
        if not bundle_dir.is_dir():
            raise BaselineAuditError(
                f"Registry-pinned baseline {key!r} -> {baseline_name!r} "
                f"does not exist at {bundle_dir}."
            )
        _assert_required_artifacts(bundle_dir)
        for artifact in sorted(bundle_dir.iterdir()):
            if artifact.is_file():
                _assert_sanitized_provenance(artifact)
        _audit_metadata(
            bundle_dir / "metadata.json",
            suite_name=suite_name,
            corridor=corridor,
            registry_key=key,
        )
        _audit_results(bundle_dir / "results.json")
        _audit_failures(bundle_dir / "failures.json")
        _audit_comparison(bundle_dir / "comparison.json")
        _audit_validation_report(bundle_dir / "validation-report.json", suite_name=suite_name)
        _audit_markdown(bundle_dir / "summary.md")
        _audit_markdown(bundle_dir / "validation-report.md")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--registry",
        type=Path,
        default=REGISTRY_PATH,
        help="Path to baseline registry JSON.",
    )
    parser.add_argument(
        "--baseline-root",
        type=Path,
        default=PUBLIC_BASELINES_DIR,
        help="Directory containing public baseline bundles.",
    )
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    try:
        audit_registry_baselines(
            registry_path=args.registry,
            baseline_root=args.baseline_root,
        )
    except BaselineAuditError as exc:
        raise SystemExit(str(exc)) from exc
    print("Registry-pinned baseline bundles passed audit.")


if __name__ == "__main__":
    main()
