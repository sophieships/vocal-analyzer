from __future__ import annotations

import json
from pathlib import Path

import pytest

from benchmarks import compare, manifest_private_local, suites


def _write_private_manifest(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "name": "private-local",
                "version": "v1",
                "archives": {
                    "session_pack": {
                        "key": "session_pack",
                        "url": "file:///tmp/session_pack.zip",
                        "format": "zip",
                    }
                },
                "entries": [
                    {
                        "entry_id": "speaker-001-neutral",
                        "dataset": "private_holdout",
                        "archive_key": "session_pack",
                        "source_name": "speaker-001-neutral.wav",
                        "speaker_id": "speaker-001",
                        "language": "en",
                        "bucket": "holdout",
                        "expected_stressor": "real user-like neutral speech",
                    }
                ],
            },
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )


def test_manifest_for_subset_returns_public_smoke_entries_only() -> None:
    manifest = suites.manifest_for_subset("public-seed", "smoke")

    assert [entry.entry_id for entry in manifest.entries] == [
        "cmu-bdl-a0001",
        "ravdess-actor01-neutral",
        "emov-sam-neutral-0001",
        "thorsten-4dd341",
    ]


def test_manifest_for_subset_rejects_smoke_for_non_public_suite() -> None:
    with pytest.raises(
        ValueError,
        match="Subset 'smoke' is only defined for the public-seed suite",
    ):
        suites.manifest_for_subset("sustained-vowel", "smoke")


def test_load_private_manifest_requires_local_file(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(manifest_private_local, "PRIVATE_LOCAL_DIR", tmp_path / "private_local")

    with pytest.raises(FileNotFoundError, match="Private-local benchmark suite is not configured"):
        manifest_private_local.load_manifest()


def test_load_private_manifest_reads_suite_manifest(monkeypatch, tmp_path: Path) -> None:
    private_dir = tmp_path / "private_local"
    manifest_path = private_dir / "manifest.json"
    monkeypatch.setattr(manifest_private_local, "PRIVATE_LOCAL_DIR", private_dir)
    _write_private_manifest(manifest_path)

    manifest = manifest_private_local.load_manifest()

    assert manifest.name == "private-local"
    assert manifest.version == "v1"
    assert manifest.archive("session_pack").format == "zip"
    assert [entry.entry_id for entry in manifest.entries] == ["speaker-001-neutral"]


def test_load_private_manifest_rejects_invalid_archive_format(
    monkeypatch,
    tmp_path: Path,
) -> None:
    private_dir = tmp_path / "private_local"
    manifest_path = private_dir / "manifest.json"
    monkeypatch.setattr(manifest_private_local, "PRIVATE_LOCAL_DIR", private_dir)
    _write_private_manifest(manifest_path)

    payload = json.loads(manifest_path.read_text())
    payload["archives"]["session_pack"]["format"] = "rar"
    manifest_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")

    with pytest.raises(ValueError, match="unsupported format"):
        manifest_private_local.load_manifest()


def test_baseline_dir_routes_private_local_to_private_root(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(suites, "PRIVATE_LOCAL_DIR", tmp_path / "private_local")

    assert compare.baseline_dir("private-v1", "private-local") == (
        tmp_path / "private_local" / "baselines" / "private-v1"
    )


def test_baseline_root_rejects_unknown_suite() -> None:
    with pytest.raises(ValueError, match="Unsupported benchmark suite"):
        suites.baseline_root("typo-suite")
