from __future__ import annotations

import json
from pathlib import Path

import pytest

from benchmarks import baseline_audit


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")


def _metadata(suite: str, *, dirty: bool = False) -> dict[str, object]:
    return {
        "artifact_dir": "<artifact-dir>",
        "baseline_version": "v1",
        "environment": {
            "machine": "ci",
            "parselmouth_version": "0.4.7",
            "platform": "linux",
            "python_version": "3.11.0",
        },
        "git": {
            "branch": "main",
            "dirty": dirty,
            "sha": "a" * 40,
            "short_sha": "aaaaaaa",
        },
        "subset": "all",
        "suite": suite,
        "timestamp": "2026-05-08T19:00:00+00:00",
    }


def _write_bundle(
    root: Path,
    *,
    suite: str,
    baseline_name: str,
    dirty: bool = False,
    comparison_passed: bool = True,
    validation_schema: str = "validation-report-v2",
) -> None:
    bundle = root / baseline_name
    bundle.mkdir(parents=True, exist_ok=True)
    _write_json(bundle / "metadata.json", _metadata(suite, dirty=dirty))
    _write_json(bundle / "results.json", [{"entry_id": f"{suite}-entry"}])
    _write_json(bundle / "failures.json", [])
    _write_json(
        bundle / "comparison.json",
        {
            "baseline_name": baseline_name,
            "failures": [],
            "passed": comparison_passed,
            "run_dir": "/tmp/run",
            "summary": {"failure_count": 0, "warning_count": 0},
            "total_files": 1,
            "warnings": [],
        },
    )
    (bundle / "summary.md").write_text("# Benchmark Run\n")
    _write_json(
        bundle / "validation-report.json",
        {
            "run_metadata": {"suite": suite},
            "schema_version": validation_schema,
        },
    )
    (bundle / "validation-report.md").write_text("# Validation Report\n")


def _write_registry(path: Path, mapping: dict[str, str]) -> None:
    _write_json(path, mapping)


def _write_release_bundles(tmp_path: Path) -> tuple[Path, Path]:
    registry_path = tmp_path / "registry.json"
    baseline_root = tmp_path / "public"
    mapping = {
        "gold-standard": "gold-standard-v1",
        "public-seed": "public-seed-v1",
        "sustained-vowel": "sustained-vowel-v1",
    }
    _write_registry(registry_path, mapping)
    for suite, baseline_name in mapping.items():
        _write_bundle(baseline_root, suite=suite, baseline_name=baseline_name)
    return registry_path, baseline_root


def test_audit_registry_baselines_accepts_complete_release_bundles(tmp_path: Path) -> None:
    registry_path, baseline_root = _write_release_bundles(tmp_path)

    baseline_audit.audit_registry_baselines(
        registry_path=registry_path,
        baseline_root=baseline_root,
    )


def test_audit_registry_baselines_requires_all_release_suites(tmp_path: Path) -> None:
    registry_path = tmp_path / "registry.json"
    baseline_root = tmp_path / "public"
    _write_registry(registry_path, {"public-seed": "public-seed-v1"})
    _write_bundle(baseline_root, suite="public-seed", baseline_name="public-seed-v1")

    with pytest.raises(baseline_audit.BaselineAuditError, match="gold-standard"):
        baseline_audit.audit_registry_baselines(
            registry_path=registry_path,
            baseline_root=baseline_root,
        )


def test_audit_registry_baselines_requires_complete_artifact_set(tmp_path: Path) -> None:
    registry_path, baseline_root = _write_release_bundles(tmp_path)
    (baseline_root / "public-seed-v1" / "validation-report.md").unlink()

    with pytest.raises(baseline_audit.BaselineAuditError, match=r"validation-report\.md"):
        baseline_audit.audit_registry_baselines(
            registry_path=registry_path,
            baseline_root=baseline_root,
        )


def test_audit_registry_baselines_rejects_dirty_metadata(tmp_path: Path) -> None:
    registry_path, baseline_root = _write_release_bundles(tmp_path)
    _write_json(
        baseline_root / "gold-standard-v1" / "metadata.json",
        _metadata("gold-standard", dirty=True),
    )

    with pytest.raises(baseline_audit.BaselineAuditError, match="dirty run metadata"):
        baseline_audit.audit_registry_baselines(
            registry_path=registry_path,
            baseline_root=baseline_root,
        )


def test_audit_registry_baselines_rejects_suite_mismatch(tmp_path: Path) -> None:
    registry_path, baseline_root = _write_release_bundles(tmp_path)
    _write_json(
        baseline_root / "sustained-vowel-v1" / "metadata.json",
        _metadata("public-seed"),
    )

    with pytest.raises(baseline_audit.BaselineAuditError, match="does not match"):
        baseline_audit.audit_registry_baselines(
            registry_path=registry_path,
            baseline_root=baseline_root,
        )


def test_audit_registry_baselines_rejects_failed_comparison(tmp_path: Path) -> None:
    registry_path, baseline_root = _write_release_bundles(tmp_path)
    _write_bundle(
        baseline_root,
        suite="public-seed",
        baseline_name="public-seed-v1",
        comparison_passed=False,
    )

    with pytest.raises(baseline_audit.BaselineAuditError, match="passing"):
        baseline_audit.audit_registry_baselines(
            registry_path=registry_path,
            baseline_root=baseline_root,
        )


def test_audit_registry_baselines_rejects_stale_validation_schema(tmp_path: Path) -> None:
    registry_path, baseline_root = _write_release_bundles(tmp_path)
    _write_bundle(
        baseline_root,
        suite="gold-standard",
        baseline_name="gold-standard-v1",
        validation_schema="validation-report-v1",
    )

    with pytest.raises(baseline_audit.BaselineAuditError, match="validation-report-v2"):
        baseline_audit.audit_registry_baselines(
            registry_path=registry_path,
            baseline_root=baseline_root,
        )
