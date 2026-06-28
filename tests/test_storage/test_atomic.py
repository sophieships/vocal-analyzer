"""Tests for the crash-safe atomic write + cross-platform lock helpers."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from vocal_analyzer.storage.atomic import atomic_write_text, locked_file


def test_atomic_write_text_creates_file_and_leaves_no_tmp(tmp_path: Path) -> None:
    target = tmp_path / "config.toml"

    atomic_write_text(target, "hello = 1\n")

    assert target.read_text(encoding="utf-8") == "hello = 1\n"
    # The temp file used during the write is renamed away, never left behind.
    assert not (tmp_path / "config.toml.tmp").exists()
    assert list(tmp_path.iterdir()) == [target]


def test_atomic_write_text_replaces_existing_content(tmp_path: Path) -> None:
    target = tmp_path / "prefs.json"
    target.write_text('{"old": true}\n', encoding="utf-8")

    atomic_write_text(target, '{"new": true}\n')

    assert target.read_text(encoding="utf-8") == '{"new": true}\n'
    assert not (tmp_path / "prefs.json.tmp").exists()


def test_atomic_write_text_creates_parent_directories(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "deep" / "config.toml"

    atomic_write_text(target, "a = 1\n")

    assert target.read_text(encoding="utf-8") == "a = 1\n"


def test_atomic_write_text_keeps_original_when_replace_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Simulate a crash/error at the replace step (the os.replace call). The
    # original file must survive intact, and no stale .tmp may linger.
    target = tmp_path / "config.toml"
    original = 'whisper_model = "small"\n'
    target.write_text(original, encoding="utf-8")

    def boom_replace(_src: object, _dst: object) -> None:
        raise OSError("simulated crash before rename")

    monkeypatch.setattr(os, "replace", boom_replace)

    with pytest.raises(OSError, match="simulated crash before rename"):
        atomic_write_text(target, 'whisper_model = "large"\n')

    # The previous config is still fully readable — the half-written data went
    # only to the temp file, which was cleaned up.
    assert target.read_text(encoding="utf-8") == original
    assert not (tmp_path / "config.toml.tmp").exists()


def test_atomic_write_text_cleans_tmp_when_write_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A failure while writing the body (e.g. disk full) must also leave the
    # original intact and remove the partial temp file.
    target = tmp_path / "prefs.json"
    original = '{"keep": true}\n'
    target.write_text(original, encoding="utf-8")

    real_fsync = os.fsync

    def boom_fsync(fd: int) -> None:
        real_fsync(fd)
        raise OSError("simulated disk-full on flush")

    monkeypatch.setattr(os, "fsync", boom_fsync)

    with pytest.raises(OSError, match="simulated disk-full on flush"):
        atomic_write_text(target, '{"partial": true}\n')

    assert target.read_text(encoding="utf-8") == original
    assert not (tmp_path / "prefs.json.tmp").exists()


def test_locked_file_yields_and_releases_on_this_platform(tmp_path: Path) -> None:
    target = tmp_path / "config.toml"

    # The lock yields, runs the body, and releases — re-acquiring the same lock
    # immediately afterwards proves it was released (a still-held exclusive lock
    # would deadlock the process-local lock on re-entry).
    with locked_file(target):
        target.write_text("first = 1\n", encoding="utf-8")
    assert (tmp_path / "config.toml.lock").exists()

    with locked_file(target):
        target.write_text("second = 2\n", encoding="utf-8")

    assert target.read_text(encoding="utf-8") == "second = 2\n"


def test_locked_file_creates_parent_directories(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "config.toml"

    with locked_file(target):
        pass

    assert (tmp_path / "nested" / "config.toml.lock").exists()
