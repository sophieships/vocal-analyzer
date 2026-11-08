"""A running server holds its data root's lock, so an index rebuild cannot run under it."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vocal_analyzer.storage.atomic import try_lock_root
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.web import analysis_runtime
from vocal_analyzer.web.app import create_app


def test_a_running_server_holds_the_root_lock_until_it_stops(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(analysis_runtime, "_job_store", JobStore(tmp_path))

    with TestClient(create_app()):
        assert try_lock_root(tmp_path, shared=False) is None

    rebuild = try_lock_root(tmp_path, shared=False)
    assert rebuild is not None
    rebuild.close()


def test_a_server_does_not_start_while_a_rebuild_holds_the_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(analysis_runtime, "_job_store", JobStore(tmp_path))
    rebuild = try_lock_root(tmp_path, shared=False)
    assert rebuild is not None

    with (
        rebuild,
        pytest.raises(RuntimeError, match="An index rebuild is running on"),
        TestClient(create_app()),
    ):
        pass
