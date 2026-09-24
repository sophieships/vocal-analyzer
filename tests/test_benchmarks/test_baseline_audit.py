from __future__ import annotations

import json
from pathlib import Path
from typing import cast

import pytest

from benchmarks import baseline_audit


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")


def _metadata(suite: str, *, dirty: bool = False, corridor: str | None = None) -> dict[str, object]:
    metadata: dict[str, object] = {
        "artifact_dir": "<artifact-dir>",
        "baseline_version": "v1",
        "environment": {
            "machine": "<machine>",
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
    if corridor is not None:
        metadata["corridor"] = corridor
    return metadata


def _write_bundle(
    root: Path,
    *,
    suite: str,
    baseline_name: str,
    dirty: bool = False,
    corridor: str | None = None,
    comparison_passed: bool = True,
    comparison_failure_count: int = 0,
    comparison_failures: list[object] | None = None,
    comparison_warning_count: int = 0,
    comparison_warnings: list[object] | None = None,
    failures: list[object] | None = None,
    results: list[object] | None = None,
    total_files: int = 1,
    validation_schema: str = "validation-report-v2",
    validation_suite: str | None = None,
) -> None:
    bundle = root / baseline_name
    bundle.mkdir(parents=True, exist_ok=True)
    _write_json(bundle / "metadata.json", _metadata(suite, dirty=dirty, corridor=corridor))
    _write_json(
        bundle / "results.json",
        results if results is not None else [{"entry_id": f"{suite}-entry"}],
    )
    _write_json(bundle / "failures.json", failures if failures is not None else [])
    _write_json(
        bundle / "comparison.json",
        {
            "baseline_name": baseline_name,
            "failures": comparison_failures if comparison_failures is not None else [],
            "passed": comparison_passed,
            "run_dir": "benchmarks/.artifacts/runs/test-run",
            "summary": {
                "failure_count": comparison_failure_count,
                "warning_count": comparison_warning_count,
            },
            "total_files": total_files,
            "warnings": comparison_warnings if comparison_warnings is not None else [],
        },
    )
    (bundle / "summary.md").write_text("# Benchmark Run\n")
    _write_json(
        bundle / "validation-report.json",
        {
            "run_dir": "benchmarks/.artifacts/runs/test-run",
            "run_metadata": {"suite": validation_suite or suite},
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
        "pvqd-pilot": "pvqd-pilot-v1",
        "public-seed": "public-seed-v1",
        "sustained-vowel": "sustained-vowel-v1",
    }
    _write_registry(registry_path, mapping)
    for suite, baseline_name in mapping.items():
        _write_bundle(baseline_root, suite=suite, baseline_name=baseline_name)
    return registry_path, baseline_root


def test_read_json_wraps_invalid_encoding(tmp_path: Path) -> None:
    path = tmp_path / "artifact.json"
    path.write_bytes(b"\xff")

    with pytest.raises(baseline_audit.BaselineAuditError, match="Invalid text encoding"):
        baseline_audit._read_json(path)


def test_read_json_wraps_os_errors(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "artifact.json"

    def raise_os_error(self: Path, *args: object, **kwargs: object) -> str:
        raise OSError("disk offline")

    monkeypatch.setattr(Path, "read_text", raise_os_error)

    with pytest.raises(baseline_audit.BaselineAuditError, match="Unable to read"):
        baseline_audit._read_json(path)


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


def _add_registry_entry(
    registry_path: Path,
    baseline_root: Path,
    key: str,
    *,
    suite: str,
    corridor: str | None,
) -> None:
    mapping = json.loads(registry_path.read_text())
    mapping[key] = f"{suite}-corridor-bundle"
    _write_registry(registry_path, mapping)
    _write_bundle(
        baseline_root,
        suite=suite,
        baseline_name=f"{suite}-corridor-bundle",
        corridor=corridor,
    )


def test_audit_registry_baselines_accepts_a_corridor_on_bundle(tmp_path: Path) -> None:
    registry_path, baseline_root = _write_release_bundles(tmp_path)
    _add_registry_entry(
        registry_path,
        baseline_root,
        "sustained-vowel:corridor-on",
        suite="sustained-vowel",
        corridor="on",
    )

    baseline_audit.audit_registry_baselines(
        registry_path=registry_path,
        baseline_root=baseline_root,
    )


@pytest.mark.parametrize("corridor", [None, "off"])
def test_audit_registry_baselines_rejects_a_corridor_on_key_pinning_a_corridor_off_bundle(
    tmp_path: Path, corridor: str | None
) -> None:
    registry_path, baseline_root = _write_release_bundles(tmp_path)
    _add_registry_entry(
        registry_path,
        baseline_root,
        "sustained-vowel:corridor-on",
        suite="sustained-vowel",
        corridor=corridor,
    )

    with pytest.raises(baseline_audit.BaselineAuditError, match="corridor-off bundle"):
        baseline_audit.audit_registry_baselines(
            registry_path=registry_path,
            baseline_root=baseline_root,
        )


def test_audit_registry_baselines_rejects_a_bare_key_pinning_a_corridor_on_bundle(
    tmp_path: Path,
) -> None:
    registry_path, baseline_root = _write_release_bundles(tmp_path)
    _add_registry_entry(
        registry_path,
        baseline_root,
        "sustained-vowel",
        suite="sustained-vowel",
        corridor="on",
    )

    with pytest.raises(baseline_audit.BaselineAuditError, match="corridor-on bundle"):
        baseline_audit.audit_registry_baselines(
            registry_path=registry_path,
            baseline_root=baseline_root,
        )


def test_audit_registry_baselines_rejects_a_missing_corridor_on_bundle(tmp_path: Path) -> None:
    registry_path, baseline_root = _write_release_bundles(tmp_path)
    mapping = json.loads(registry_path.read_text())
    mapping["sustained-vowel:corridor-on"] = "sustained-vowel-corridor-on-v1"
    _write_registry(registry_path, mapping)

    with pytest.raises(baseline_audit.BaselineAuditError, match="does not exist"):
        baseline_audit.audit_registry_baselines(
            registry_path=registry_path,
            baseline_root=baseline_root,
        )


@pytest.mark.parametrize(
    "key",
    ["sustained-vowel:corridor-off", "public-seed:smoke", "klattwerk-typo"],
)
def test_audit_registry_baselines_rejects_unknown_registry_keys(tmp_path: Path, key: str) -> None:
    registry_path, baseline_root = _write_release_bundles(tmp_path)
    _add_registry_entry(registry_path, baseline_root, key, suite="sustained-vowel", corridor=None)

    with pytest.raises(baseline_audit.BaselineAuditError, match="not a known suite"):
        baseline_audit.audit_registry_baselines(
            registry_path=registry_path,
            baseline_root=baseline_root,
        )


def test_audit_registry_baselines_rejects_invalid_registry_values(tmp_path: Path) -> None:
    registry_path = tmp_path / "registry.json"
    _write_registry(
        registry_path,
        {
            "gold-standard": "",
            "public-seed": "public-seed-v1",
            "sustained-vowel": "sustained-vowel-v1",
        },
    )

    with pytest.raises(baseline_audit.BaselineAuditError, match="non-empty string"):
        baseline_audit.audit_registry_baselines(
            registry_path=registry_path,
            baseline_root=tmp_path / "public",
        )


def test_audit_registry_baselines_requires_complete_artifact_set(tmp_path: Path) -> None:
    registry_path, baseline_root = _write_release_bundles(tmp_path)
    (baseline_root / "public-seed-v1" / "validation-report.md").unlink()

    with pytest.raises(baseline_audit.BaselineAuditError, match=r"validation-report\.md"):
        baseline_audit.audit_registry_baselines(
            registry_path=registry_path,
            baseline_root=baseline_root,
        )


def test_audit_registry_baselines_rejects_empty_results(tmp_path: Path) -> None:
    registry_path, baseline_root = _write_release_bundles(tmp_path)
    _write_bundle(
        baseline_root,
        suite="public-seed",
        baseline_name="public-seed-v1",
        results=[],
    )

    with pytest.raises(baseline_audit.BaselineAuditError, match="non-empty JSON array"):
        baseline_audit.audit_registry_baselines(
            registry_path=registry_path,
            baseline_root=baseline_root,
        )


def test_audit_registry_baselines_rejects_results_without_entry_ids(tmp_path: Path) -> None:
    registry_path, baseline_root = _write_release_bundles(tmp_path)
    _write_bundle(
        baseline_root,
        suite="public-seed",
        baseline_name="public-seed-v1",
        results=[{"dataset": "public_seed"}],
    )

    with pytest.raises(baseline_audit.BaselineAuditError, match="entry_id"):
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


def test_audit_registry_baselines_rejects_subset_baselines(tmp_path: Path) -> None:
    registry_path, baseline_root = _write_release_bundles(tmp_path)
    metadata = _metadata("public-seed")
    metadata["subset"] = "smoke"
    _write_json(baseline_root / "public-seed-v1" / "metadata.json", metadata)

    with pytest.raises(baseline_audit.BaselineAuditError, match="all-subset"):
        baseline_audit.audit_registry_baselines(
            registry_path=registry_path,
            baseline_root=baseline_root,
        )


def test_audit_registry_baselines_rejects_unsanitized_artifact_dir(tmp_path: Path) -> None:
    registry_path, baseline_root = _write_release_bundles(tmp_path)
    metadata = _metadata("public-seed")
    metadata["artifact_dir"] = "/tmp/run"
    _write_json(baseline_root / "public-seed-v1" / "metadata.json", metadata)

    with pytest.raises(baseline_audit.BaselineAuditError, match="sanitize artifact_dir"):
        baseline_audit.audit_registry_baselines(
            registry_path=registry_path,
            baseline_root=baseline_root,
        )


def test_audit_registry_baselines_rejects_absolute_comparison_run_dir(
    tmp_path: Path,
) -> None:
    registry_path, baseline_root = _write_release_bundles(tmp_path)
    comparison_path = baseline_root / "public-seed-v1" / "comparison.json"
    comparison = json.loads(comparison_path.read_text())
    comparison["run_dir"] = "/tmp/run"
    _write_json(comparison_path, comparison)

    with pytest.raises(baseline_audit.BaselineAuditError, match="run_dir must be relative"):
        baseline_audit.audit_registry_baselines(
            registry_path=registry_path,
            baseline_root=baseline_root,
        )


def test_audit_registry_baselines_rejects_absolute_validation_report_run_dir(
    tmp_path: Path,
) -> None:
    registry_path, baseline_root = _write_release_bundles(tmp_path)
    report_path = baseline_root / "public-seed-v1" / "validation-report.json"
    report = json.loads(report_path.read_text())
    report["run_dir"] = "/tmp/run"
    _write_json(report_path, report)

    with pytest.raises(baseline_audit.BaselineAuditError, match="run_dir must be relative"):
        baseline_audit.audit_registry_baselines(
            registry_path=registry_path,
            baseline_root=baseline_root,
        )


def test_audit_registry_baselines_rejects_unsanitized_metadata_machine(tmp_path: Path) -> None:
    registry_path, baseline_root = _write_release_bundles(tmp_path)
    metadata = _metadata("public-seed")
    cast(dict, metadata["environment"])["machine"] = "dev.lan"
    _write_json(baseline_root / "public-seed-v1" / "metadata.json", metadata)

    with pytest.raises(baseline_audit.BaselineAuditError, match=r"environment\.machine"):
        baseline_audit.audit_registry_baselines(
            registry_path=registry_path,
            baseline_root=baseline_root,
        )


def test_audit_registry_baselines_rejects_unsanitized_validation_report_artifact_dir(
    tmp_path: Path,
) -> None:
    registry_path, baseline_root = _write_release_bundles(tmp_path)
    report_path = baseline_root / "public-seed-v1" / "validation-report.json"
    report = json.loads(report_path.read_text())
    report["run_metadata"]["artifact_dir"] = "/opt/ci/runs/x"
    _write_json(report_path, report)

    with pytest.raises(
        baseline_audit.BaselineAuditError, match=r"must sanitize run_metadata\.artifact_dir"
    ):
        baseline_audit.audit_registry_baselines(
            registry_path=registry_path,
            baseline_root=baseline_root,
        )


def test_audit_registry_baselines_rejects_local_path_leak_in_any_file(tmp_path: Path) -> None:
    registry_path, baseline_root = _write_release_bundles(tmp_path)
    summary_path = baseline_root / "public-seed-v1" / "summary.md"
    summary_path.write_text("# Benchmark Run\n- Run directory: /Users/dev/repo/run\n")

    with pytest.raises(baseline_audit.BaselineAuditError, match="developer-local absolute path"):
        baseline_audit.audit_registry_baselines(
            registry_path=registry_path,
            baseline_root=baseline_root,
        )


def test_audit_registry_baselines_rejects_host_identifier_in_markdown(tmp_path: Path) -> None:
    registry_path, baseline_root = _write_release_bundles(tmp_path)
    summary_path = baseline_root / "public-seed-v1" / "summary.md"
    summary_path.write_text("# Benchmark Run\n- Machine: dev.lan\n")

    with pytest.raises(baseline_audit.BaselineAuditError, match="host identifier"):
        baseline_audit.audit_registry_baselines(
            registry_path=registry_path,
            baseline_root=baseline_root,
        )


def test_audit_registry_baselines_rejects_nonempty_failure_artifact(tmp_path: Path) -> None:
    registry_path, baseline_root = _write_release_bundles(tmp_path)
    _write_bundle(
        baseline_root,
        suite="public-seed",
        baseline_name="public-seed-v1",
        failures=[{"entry_id": "entry-1", "error": "boom"}],
    )

    with pytest.raises(baseline_audit.BaselineAuditError, match="empty JSON array"):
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


def test_audit_registry_baselines_rejects_missing_comparison_summary(tmp_path: Path) -> None:
    registry_path, baseline_root = _write_release_bundles(tmp_path)
    _write_json(
        baseline_root / "public-seed-v1" / "comparison.json",
        {
            "baseline_name": "public-seed-v1",
            "failures": [],
            "passed": True,
            "run_dir": "benchmarks/.artifacts/runs/test-run",
            "total_files": 1,
            "warnings": [],
        },
    )

    with pytest.raises(baseline_audit.BaselineAuditError, match="summary object"):
        baseline_audit.audit_registry_baselines(
            registry_path=registry_path,
            baseline_root=baseline_root,
        )


def test_audit_registry_baselines_allows_comparison_against_previous_baseline(
    tmp_path: Path,
) -> None:
    registry_path, baseline_root = _write_release_bundles(tmp_path)
    _write_json(
        baseline_root / "public-seed-v1" / "comparison.json",
        {
            "baseline_name": "public-seed-v0",
            "failures": [],
            "passed": True,
            "run_dir": "benchmarks/.artifacts/runs/test-run",
            "summary": {"failure_count": 0, "warning_count": 0},
            "total_files": 1,
            "warnings": [],
        },
    )

    baseline_audit.audit_registry_baselines(
        registry_path=registry_path,
        baseline_root=baseline_root,
    )


def test_audit_registry_baselines_rejects_missing_comparison_name(tmp_path: Path) -> None:
    registry_path, baseline_root = _write_release_bundles(tmp_path)
    _write_json(
        baseline_root / "public-seed-v1" / "comparison.json",
        {
            "baseline_name": "",
            "failures": [],
            "passed": True,
            "run_dir": "benchmarks/.artifacts/runs/test-run",
            "summary": {"failure_count": 0, "warning_count": 0},
            "total_files": 1,
            "warnings": [],
        },
    )

    with pytest.raises(baseline_audit.BaselineAuditError, match="baseline_name"):
        baseline_audit.audit_registry_baselines(
            registry_path=registry_path,
            baseline_root=baseline_root,
        )


def test_audit_registry_baselines_rejects_bool_summary_counts(tmp_path: Path) -> None:
    registry_path, baseline_root = _write_release_bundles(tmp_path)
    _write_json(
        baseline_root / "public-seed-v1" / "comparison.json",
        {
            "baseline_name": "public-seed-v1",
            "failures": [],
            "passed": True,
            "run_dir": "benchmarks/.artifacts/runs/test-run",
            "summary": {"failure_count": False, "warning_count": 0},
            "total_files": 1,
            "warnings": [],
        },
    )

    with pytest.raises(baseline_audit.BaselineAuditError, match="zero failures"):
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


def test_audit_registry_baselines_rejects_bool_total_file_count(tmp_path: Path) -> None:
    registry_path, baseline_root = _write_release_bundles(tmp_path)
    _write_bundle(
        baseline_root,
        suite="public-seed",
        baseline_name="public-seed-v1",
        total_files=True,
    )

    with pytest.raises(baseline_audit.BaselineAuditError, match="total_files"):
        baseline_audit.audit_registry_baselines(
            registry_path=registry_path,
            baseline_root=baseline_root,
        )


def test_audit_registry_baselines_rejects_comparison_failures(tmp_path: Path) -> None:
    registry_path, baseline_root = _write_release_bundles(tmp_path)
    _write_bundle(
        baseline_root,
        suite="public-seed",
        baseline_name="public-seed-v1",
        comparison_failure_count=1,
        comparison_failures=[{"kind": "metric_delta"}],
    )

    with pytest.raises(baseline_audit.BaselineAuditError, match="comparison failures"):
        baseline_audit.audit_registry_baselines(
            registry_path=registry_path,
            baseline_root=baseline_root,
        )


def test_audit_registry_baselines_allows_reviewed_comparison_warnings(tmp_path: Path) -> None:
    registry_path, baseline_root = _write_release_bundles(tmp_path)
    _write_bundle(
        baseline_root,
        suite="public-seed",
        baseline_name="public-seed-v1",
        comparison_warning_count=1,
        comparison_warnings=[{"kind": "missing_baseline"}],
    )

    baseline_audit.audit_registry_baselines(
        registry_path=registry_path,
        baseline_root=baseline_root,
    )


def test_audit_registry_baselines_rejects_warning_count_mismatch(tmp_path: Path) -> None:
    registry_path, baseline_root = _write_release_bundles(tmp_path)
    _write_bundle(
        baseline_root,
        suite="public-seed",
        baseline_name="public-seed-v1",
        comparison_warning_count=0,
        comparison_warnings=[{"kind": "missing_baseline"}],
    )

    with pytest.raises(baseline_audit.BaselineAuditError, match="warning_count"):
        baseline_audit.audit_registry_baselines(
            registry_path=registry_path,
            baseline_root=baseline_root,
        )


def test_audit_registry_baselines_rejects_missing_total_file_count(tmp_path: Path) -> None:
    registry_path, baseline_root = _write_release_bundles(tmp_path)
    _write_bundle(
        baseline_root,
        suite="public-seed",
        baseline_name="public-seed-v1",
        total_files=0,
    )

    with pytest.raises(baseline_audit.BaselineAuditError, match="total_files"):
        baseline_audit.audit_registry_baselines(
            registry_path=registry_path,
            baseline_root=baseline_root,
        )


def test_audit_registry_baselines_rejects_empty_markdown(tmp_path: Path) -> None:
    registry_path, baseline_root = _write_release_bundles(tmp_path)
    (baseline_root / "public-seed-v1" / "summary.md").write_text("\n")

    with pytest.raises(baseline_audit.BaselineAuditError, match="must not be empty"):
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


def test_audit_registry_baselines_rejects_validation_suite_mismatch(tmp_path: Path) -> None:
    registry_path, baseline_root = _write_release_bundles(tmp_path)
    _write_bundle(
        baseline_root,
        suite="gold-standard",
        baseline_name="gold-standard-v1",
        validation_suite="public-seed",
    )

    with pytest.raises(baseline_audit.BaselineAuditError, match=r"run_metadata\.suite"):
        baseline_audit.audit_registry_baselines(
            registry_path=registry_path,
            baseline_root=baseline_root,
        )
