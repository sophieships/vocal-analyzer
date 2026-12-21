from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from vocal_analyzer.storage.job_rows import Job
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.storage.session_embeddings import (
    SESSION_EMBEDDING_FILENAME,
    SessionEmbedding,
    load_session_embedding,
    save_session_embedding,
)


def test_session_embedding_round_trip_is_job_local(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    store.create(Job.new(id="session-1", input={}))
    path = store.session_embedding_path("session-1")
    embedding = SessionEmbedding(
        embedding=(0.6, 0.8),
        model_name="wespeaker_voxceleb_resnet34",
        model_version="LM",
        artifact_sha256="a" * 64,
        preprocessing_id="b" * 64,
    )

    save_session_embedding(path, embedding)

    assert path.name == SESSION_EMBEDDING_FILENAME
    assert path.parent == tmp_path / "jobs" / "session-1"
    assert load_session_embedding(path) == embedding
    assert json.loads(path.read_text())["schema_version"] == 2
    assert path.stat().st_mode & 0o077 == 0


def test_session_embedding_publication_reserves_sqlite_writer(tmp_path, monkeypatch):
    store = JobStore(tmp_path)
    store.create(Job.new(id="session"))
    embedding = SessionEmbedding(embedding=(1.0, 0.0), model_name="model", model_version="version")

    with closing(sqlite3.connect(store.db_path, timeout=0)) as other_writer:
        check_attempt = store.attempt_is_current

        def assert_writer_reserved():
            with pytest.raises(sqlite3.OperationalError, match="database is locked"):
                other_writer.execute("BEGIN IMMEDIATE")

        def check_current(job_id, attempt):
            assert_writer_reserved()
            return check_attempt(job_id, attempt)

        def write_sidecar(path, vector):
            assert_writer_reserved()
            save_session_embedding(path, vector)

        monkeypatch.setattr(store, "attempt_is_current", check_current)
        monkeypatch.setattr(
            "vocal_analyzer.storage.job_storage.save_session_embedding", write_sidecar
        )

        assert store.save_session_embedding_if_current("session", 0, embedding)

        other_writer.execute("BEGIN IMMEDIATE")

    assert load_session_embedding(store.session_embedding_path("session")).embedding == (1.0, 0.0)


def test_schema_1_sidecar_loads_as_legacy(tmp_path: Path) -> None:
    path = tmp_path / SESSION_EMBEDDING_FILENAME
    path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "embedding": [0.6, 0.8],
                "model_name": "wespeaker_voxceleb_resnet34",
                "model_version": "LM",
            }
        )
    )

    loaded = load_session_embedding(path)

    assert loaded.legacy
    assert loaded.artifact_sha256 is None
    assert loaded.preprocessing_id is None


def test_session_embedding_does_not_resurrect_a_deleted_job(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    path = store.session_embedding_path("deleted-session")
    embedding = SessionEmbedding(embedding=(1.0,), model_name="model", model_version="version")

    with pytest.raises(FileNotFoundError):
        save_session_embedding(path, embedding)

    assert not path.parent.exists()


def test_session_embedding_load_hardens_a_legacy_permissive_sidecar(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    store.create(Job.new(id="legacy-load", input={}))
    path = store.session_embedding_path("legacy-load")
    embedding = SessionEmbedding(embedding=(1.0,), model_name="model", model_version="version")
    path.write_text(json.dumps(embedding.to_dict()))
    path.chmod(0o644)

    assert load_session_embedding(path) == embedding

    assert path.stat().st_mode & 0o077 == 0


def test_session_embedding_load_survives_an_unhardenable_sidecar(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Hardening is best-effort: a chmod failure (read-only mount, foreign-owned
    file) must never turn a readable embedding into a dropped one."""
    store = JobStore(tmp_path)
    store.create(Job.new(id="frozen-load", input={}))
    path = store.session_embedding_path("frozen-load")
    embedding = SessionEmbedding(embedding=(1.0,), model_name="model", model_version="version")
    path.write_text(json.dumps(embedding.to_dict()))
    path.chmod(0o644)

    def frozen_chmod(self: Path, mode: int) -> None:
        raise PermissionError("simulated read-only mount")

    monkeypatch.setattr(Path, "chmod", frozen_chmod)

    assert load_session_embedding(path) == embedding


@pytest.mark.parametrize(
    "payload, message",
    [
        (
            {"schema_version": 3, "embedding": [1], "model_name": "m", "model_version": "v"},
            "schema_version",
        ),
        (
            {"schema_version": 2, "embedding": [1], "model_name": "m", "model_version": "v"},
            "identity",
        ),
        (
            {"schema_version": 1, "embedding": [], "model_name": "m", "model_version": "v"},
            "non-empty list",
        ),
        (
            {
                "schema_version": 1,
                "embedding": [float("nan")],
                "model_name": "m",
                "model_version": "v",
            },
            "finite",
        ),
        (
            {"schema_version": 1, "embedding": [1], "model_name": "", "model_version": "v"},
            "model_name",
        ),
    ],
)
def test_session_embedding_rejects_malformed_payload(
    tmp_path: Path,
    payload: dict[str, object],
    message: str,
) -> None:
    path = tmp_path / SESSION_EMBEDDING_FILENAME
    path.write_text(json.dumps(payload))

    with pytest.raises(ValueError, match=message):
        load_session_embedding(path)


def test_missing_session_embedding_is_distinct(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_session_embedding(tmp_path / SESSION_EMBEDDING_FILENAME)
