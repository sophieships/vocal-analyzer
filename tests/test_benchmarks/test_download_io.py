"""Tests for the shared downloader file helpers."""

from __future__ import annotations

from pathlib import Path

import pytest

from benchmarks import download_io


def test_write_json_atomic_cleans_up_temp_file_when_replace_fails(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    path = tmp_path / "provenance.json"
    original_error = OSError("permission denied")

    def fake_replace(self: Path, target: Path) -> None:
        assert self.parent == tmp_path
        assert target == path
        raise original_error

    monkeypatch.setattr(type(path), "replace", fake_replace)

    with pytest.raises(OSError) as exc_info:
        download_io._write_json_atomic(path, {"source_type": "huggingface_rows"})

    assert exc_info.value is original_error
    assert path.exists() is False
    assert list(tmp_path.glob("*.tmp")) == []
