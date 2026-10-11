"""Tests for enrollment CRUD and name sanitisation."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

from vocal_analyzer.models.speaker import sanitize_name
from vocal_analyzer.storage.enrollments import (
    Enrollment,
    EnrollmentNotFoundError,
    list_enrollments,
    load_enrollment,
    save_enrollment,
)


def _save_default(directory: Path, **overrides) -> Path:
    base = dict(
        name="my_target",
        embedding=(0.1, 0.2, 0.3),
        embedding_model_name="wespeaker_voxceleb_resnet34",
        embedding_model_version="LM",
        artifact_sha256="a" * 64,
        preprocessing_id="b" * 64,
        source_path="/recordings/target.wav",
        source_sha256="abc123",
        directory=directory,
    )
    base.update(overrides)
    return save_enrollment(**base)


def test_save_and_load_round_trip(tmp_path: Path) -> None:
    _save_default(tmp_path)

    loaded = load_enrollment("my_target", directory=tmp_path)

    assert loaded.name == "my_target"
    assert loaded.embedding == (0.1, 0.2, 0.3)
    assert loaded.embedding_model_name == "wespeaker_voxceleb_resnet34"
    assert loaded.embedding_model_version == "LM"
    assert loaded.source_path == "/recordings/target.wav"
    assert loaded.source_sha256 == "abc123"
    assert loaded.artifact_sha256 == "a" * 64
    assert loaded.preprocessing_id == "b" * 64
    assert loaded.created_at  # non-empty ISO 8601 string
    # Enrollments carry raw speaker embeddings — private like session sidecars.
    assert (tmp_path / "my_target.json").stat().st_mode & 0o077 == 0


def test_enrollment_written_before_identity_fields_loads_as_legacy(tmp_path: Path) -> None:
    (tmp_path / "old.json").write_text(
        json.dumps(
            {
                "name": "old",
                "embedding": [0.6, 0.8],
                "embedding_model_name": "wespeaker_voxceleb_resnet34",
                "embedding_model_version": "LM",
                "source_path": "/p",
                "source_sha256": "sha",
                "created_at": "2026-04-18T12:00:00+00:00",
            }
        )
    )

    loaded = load_enrollment("old", directory=tmp_path)

    assert loaded.artifact_sha256 is None
    assert loaded.preprocessing_id is None


def test_enrollment_rejects_half_an_identity() -> None:
    with pytest.raises(ValueError, match="set together"):
        Enrollment(
            name="x",
            embedding=(0.1, 0.2),
            embedding_model_name="m",
            embedding_model_version="v",
            source_path="/p",
            source_sha256="sha",
            created_at="2026-04-18T12:00:00+00:00",
            artifact_sha256="a" * 64,
        )


def test_save_enrollment_sanitises_name(tmp_path: Path) -> None:
    path = _save_default(tmp_path, name="My_Target-Voice")

    assert path.name == "my_target-voice.json"


def test_load_enrollment_missing_raises(tmp_path: Path) -> None:
    with pytest.raises(EnrollmentNotFoundError, match="no enrollment named"):
        load_enrollment("nobody", directory=tmp_path)


def test_list_enrollments_empty_for_missing_dir(tmp_path: Path) -> None:
    assert list_enrollments(directory=tmp_path / "nowhere") == []


def test_list_enrollments_sorts_most_recent_first(tmp_path: Path) -> None:
    _save_default(tmp_path, name="a", created_at="2026-01-01T00:00:00+00:00")
    _save_default(tmp_path, name="b", created_at="2026-03-05T00:00:00+00:00")
    _save_default(tmp_path, name="c", created_at="2026-02-01T00:00:00+00:00")

    listed = list_enrollments(directory=tmp_path)

    assert [e.name for e in listed] == ["b", "c", "a"]


def test_list_enrollments_skips_malformed(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    _save_default(tmp_path, name="valid")
    (tmp_path / "broken.json").write_text("{not json")

    with caplog.at_level(logging.WARNING, logger="vocal_analyzer.storage.enrollments"):
        listed = list_enrollments(directory=tmp_path)

    assert [e.name for e in listed] == ["valid"]
    assert "Skipping malformed enrollment file" in caplog.text


def test_save_enrollment_overwrites_same_name(tmp_path: Path) -> None:
    first = _save_default(tmp_path, embedding=(0.1, 0.2))
    second = _save_default(tmp_path, embedding=(0.3, 0.4))

    assert first == second
    loaded = load_enrollment("my_target", directory=tmp_path)
    assert loaded.embedding == (0.3, 0.4)


def test_enrollment_from_dict_rejects_empty_embedding() -> None:
    with pytest.raises(ValueError, match="non-empty list"):
        Enrollment.from_dict(
            {
                "name": "x",
                "embedding": [],
                "embedding_model_name": "m",
                "embedding_model_version": "v",
                "source_path": "/p",
                "source_sha256": "sha",
                "created_at": "2026-04-18T12:00:00+00:00",
            }
        )


def test_enrollment_from_dict_rejects_non_finite_embedding() -> None:
    with pytest.raises(ValueError, match="finite floats"):
        Enrollment.from_dict(
            {
                "name": "x",
                "embedding": [1.0, float("nan"), 3.0],
                "embedding_model_name": "m",
                "embedding_model_version": "v",
                "source_path": "/p",
                "source_sha256": "sha",
                "created_at": "2026-04-18T12:00:00+00:00",
            }
        )


def test_enrollment_direct_construction_rejects_empty_name() -> None:
    with pytest.raises(ValueError, match="name must be non-empty"):
        Enrollment(
            name="",
            embedding=(0.1, 0.2),
            embedding_model_name="m",
            embedding_model_version="v",
            source_path="/p",
            source_sha256="sha",
            created_at="2026-04-18T12:00:00+00:00",
        )


def test_enrollment_direct_construction_rejects_empty_embedding() -> None:
    with pytest.raises(ValueError, match="embedding must be non-empty"):
        Enrollment(
            name="x",
            embedding=(),
            embedding_model_name="m",
            embedding_model_version="v",
            source_path="/p",
            source_sha256="sha",
            created_at="2026-04-18T12:00:00+00:00",
        )


def test_enrollment_direct_construction_rejects_non_finite_embedding() -> None:
    with pytest.raises(ValueError, match="finite floats"):
        Enrollment(
            name="x",
            embedding=(1.0, float("inf"), 3.0),
            embedding_model_name="m",
            embedding_model_version="v",
            source_path="/p",
            source_sha256="sha",
            created_at="2026-04-18T12:00:00+00:00",
        )


@pytest.mark.parametrize(
    "field",
    [
        "embedding_model_name",
        "embedding_model_version",
        "source_path",
        "source_sha256",
        "created_at",
    ],
)
def test_enrollment_direct_construction_rejects_empty_string_field(field: str) -> None:
    kwargs = dict(
        name="x",
        embedding=(0.1, 0.2),
        embedding_model_name="m",
        embedding_model_version="v",
        source_path="/p",
        source_sha256="sha",
        created_at="2026-04-18T12:00:00+00:00",
    )
    kwargs[field] = ""
    with pytest.raises(ValueError, match=f"enrollment.{field}"):
        Enrollment(**kwargs)


@pytest.mark.parametrize(
    "bad_name",
    [
        "",
        "   ",
        ".hidden",
        "with space",
        "has/slash",
        "has\\slash",
        "has:colon",
        "x" * 65,
    ],
)
def test_sanitize_name_rejects_invalid(bad_name: str) -> None:
    with pytest.raises(ValueError):
        sanitize_name(bad_name)


def test_sanitize_name_rejects_unicode_letters() -> None:
    with pytest.raises(ValueError, match="lowercase letters"):
        sanitize_name("café")


def test_sanitize_name_lowercases_and_trims() -> None:
    assert sanitize_name("  My_Target-V1  ") == "my_target-v1"


def test_sanitize_name_rejects_non_string() -> None:
    with pytest.raises(ValueError, match="must be a string"):
        sanitize_name(None)  # type: ignore[arg-type]


def test_list_enrollments_skips_non_dict_json(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    # A hand-edited enrollment file containing top-level JSON null,
    # list, or scalar raises TypeError inside Enrollment.from_dict.
    # list_enrollments must skip it with a warning, not crash the
    # `list-references` CLI command.
    _save_default(tmp_path, name="good")
    (tmp_path / "bad-list.json").write_text("[]")
    (tmp_path / "bad-null.json").write_text("null")

    with caplog.at_level(logging.WARNING):
        listed = list_enrollments(directory=tmp_path)

    assert [e.name for e in listed] == ["good"]
    assert any("bad-list.json" in r.message for r in caplog.records)


def test_save_enrollment_cleans_up_tmp_on_os_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Force os.replace to fail after the tmp file has been written. The
    # tmp must not survive the failed save, or later runs see stale files.
    import vocal_analyzer.storage.atomic as storage_module

    def raise_os_error(_src: str, _dst: str) -> None:
        raise OSError("simulated rename failure")

    monkeypatch.setattr(storage_module.os, "replace", raise_os_error)

    with pytest.raises(OSError, match="simulated rename failure"):
        _save_default(tmp_path)

    # No .tmp (or any other) artefact should be left behind in tmp_path.
    leftovers = list(tmp_path.iterdir())
    assert leftovers == [], f"unexpected files left after failed save: {leftovers}"
