"""Tests for the crash-safe atomic write + cross-platform lock helpers."""

from __future__ import annotations

import errno
import logging
import os
import stat
import threading
from pathlib import Path

import pytest

from tests.helpers.fsync_trace import FsyncTrace
from vocal_analyzer.storage import atomic
from vocal_analyzer.storage.atomic import atomic_write_text, locked_file, move_aside_unparseable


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


def test_atomic_write_text_preserves_existing_permissions(tmp_path: Path) -> None:
    target = tmp_path / "preferences.json"
    target.write_text('{"old": true}\n', encoding="utf-8")
    target.chmod(0o600)

    atomic_write_text(target, '{"new": true}\n')

    assert stat.S_IMODE(target.stat().st_mode) == 0o600


def test_atomic_write_text_new_file_honors_umask(tmp_path: Path) -> None:
    target = tmp_path / "preferences.json"
    previous_umask = os.umask(0o077)
    try:
        atomic_write_text(target, '{"private": true}\n')
    finally:
        os.umask(previous_umask)

    assert stat.S_IMODE(target.stat().st_mode) == 0o600


def test_atomic_write_text_can_refuse_to_recreate_a_missing_owner(tmp_path: Path) -> None:
    target = tmp_path / "deleted-job" / "private.json"

    with pytest.raises(FileNotFoundError):
        atomic_write_text(target, "{}\n", create_parent=False)

    assert not target.parent.exists()


def test_atomic_write_text_private_mode_survives_a_permissive_stale_temp(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """os.open applies its mode only on CREATE: a permissive temp left by an
    interrupted earlier write must not carry its old mode through the trunc
    while the sensitive payload is written. The stale temp is removed first,
    so the write-time mode is private, not just the final mode."""
    target = tmp_path / "private.json"
    stale = tmp_path / "private.json.tmp"
    stale.write_text("old")
    stale.chmod(0o666)
    observed: list[int] = []
    real_fsync = os.fsync

    def spy_fsync(fd: int) -> None:
        if stat.S_ISREG(os.fstat(fd).st_mode):
            observed.append(stat.S_IMODE(stale.stat().st_mode))
        real_fsync(fd)

    monkeypatch.setattr(os, "fsync", spy_fsync)

    atomic_write_text(target, "{}\n", file_mode=0o600)

    assert observed == [0o600]
    assert stat.S_IMODE(target.stat().st_mode) == 0o600


def test_atomic_write_text_private_mode_is_private_during_the_write(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An explicit file_mode wins at creation: replacing a permissive legacy
    target must never expose the new payload at the old mode, even mid-write."""
    target = tmp_path / "private.json"
    target.write_text("old")
    target.chmod(0o644)
    tmp = tmp_path / "private.json.tmp"
    observed: list[int] = []
    real_fsync = os.fsync

    def spy_fsync(fd: int) -> None:
        if stat.S_ISREG(os.fstat(fd).st_mode):
            observed.append(stat.S_IMODE(tmp.stat().st_mode))
        real_fsync(fd)

    monkeypatch.setattr(os, "fsync", spy_fsync)

    atomic_write_text(target, "{}\n", file_mode=0o600)

    assert observed == [0o600]
    assert stat.S_IMODE(target.stat().st_mode) == 0o600


def test_atomic_write_text_private_mode_survives_an_unremovable_stale_temp(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Even when the pre-open unlink of a permissive stale temp fails, the
    reused inode is narrowed (fchmod on the fd) before any payload byte is
    written."""
    target = tmp_path / "private.json"
    stale = tmp_path / "private.json.tmp"
    stale.write_text("old")
    stale.chmod(0o666)
    real_unlink = Path.unlink

    def stubborn_unlink(self: Path, missing_ok: bool = False) -> None:
        if self == stale:
            raise PermissionError("simulated: cannot remove stale temp")
        real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", stubborn_unlink)
    observed: list[int] = []
    real_fsync = os.fsync

    def spy_fsync(fd: int) -> None:
        if stat.S_ISREG(os.fstat(fd).st_mode):
            observed.append(stat.S_IMODE(stale.stat().st_mode))
        real_fsync(fd)

    monkeypatch.setattr(os, "fsync", spy_fsync)

    atomic_write_text(target, "{}\n", file_mode=0o600)

    assert observed == [0o600]
    assert stat.S_IMODE(target.stat().st_mode) == 0o600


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


def test_atomic_write_text_preserves_original_error_when_cleanup_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # If the tmp-file cleanup in the failure path itself raises (e.g. a
    # PermissionError on Windows), the ORIGINAL failure — here a disk-full
    # OSError from os.replace — must still be the surfaced exception, not the
    # cleanup error that masks the real cause.
    target = tmp_path / "config.toml"
    target.write_text('whisper_model = "small"\n', encoding="utf-8")

    def boom_replace(_src: object, _dst: object) -> None:
        raise OSError("no space left on device")

    def boom_unlink(*_args: object, **_kwargs: object) -> None:
        raise PermissionError("tmp file locked by another handle")

    monkeypatch.setattr(os, "replace", boom_replace)
    monkeypatch.setattr(Path, "unlink", boom_unlink)

    with pytest.raises(OSError, match="no space left on device"):
        atomic_write_text(target, 'whisper_model = "medium"\n')


def test_atomic_write_text_honors_encoding_and_non_ascii(tmp_path: Path) -> None:
    # The encoding argument must be plumbed through; round-trip non-ASCII
    # content (an IPA vowel symbol relevant to this project's domain).
    target = tmp_path / "new" / "nested" / "config.toml"
    body = 'note = "ɛ open-mid front"\n'

    atomic_write_text(target, body, encoding="utf-8")

    assert target.read_text(encoding="utf-8") == body
    # Bytes were written as UTF-8 (its default), not some other codec.
    assert "ɛ".encode() in target.read_bytes()


def test_atomic_write_text_writes_empty_body(tmp_path: Path) -> None:
    target = tmp_path / "config.toml"
    target.write_text("old = 1\n", encoding="utf-8")

    atomic_write_text(target, "")

    assert target.read_text(encoding="utf-8") == ""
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


def test_locked_file_creates_parent_directories(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "config.toml"

    with locked_file(target):
        pass

    assert (tmp_path / "nested" / "config.toml.lock").exists()


def test_locked_file_is_mutually_exclusive_across_threads(tmp_path: Path) -> None:
    """A second thread cannot enter ``locked_file`` for the same path until the
    first releases — the helper's whole purpose. Deterministic: events with
    bounded waits, no sleeps as synchronization, no failure leaves the lock held.

    Guards against a refactor that dropped the lock entirely (which the
    yields-and-releases test would NOT catch, since it never contends).
    """
    target = tmp_path / "config.toml"
    main_holds = threading.Event()
    second_entered = threading.Event()
    release_main = threading.Event()
    order: list[str] = []

    def contender() -> None:
        # Wait until the main thread is provably inside the lock, then try to
        # enter. If the lock is exclusive this blocks until release_main is set.
        assert main_holds.wait(timeout=2.0)
        with locked_file(target):
            order.append("second-entered")
            second_entered.set()

    thread = threading.Thread(target=contender, name="lock-contender", daemon=True)
    try:
        thread.start()
        with locked_file(target):
            order.append("main-entered")
            main_holds.set()
            # While we hold the lock, the contender must NOT have entered.
            assert not second_entered.wait(timeout=0.2), "lock was not exclusive"
            order.append("main-still-holding")
            release_main.set()
        # After release, the contender promptly acquires and finishes.
        assert second_entered.wait(timeout=2.0)
    finally:
        release_main.set()
        thread.join(timeout=2.0)
        assert not thread.is_alive()

    # The contender entered strictly after the main thread had finished holding.
    assert order == ["main-entered", "main-still-holding", "second-entered"]


def test_atomic_write_text_fsyncs_the_parent_directory_after_the_replace(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The rename is durable only once the directory holding it is fsync'd:
    data first, then the replace, then the parent, whose descriptor is closed."""
    (tmp_path / "data").mkdir()
    trace = FsyncTrace(monkeypatch)

    atomic_write_text(tmp_path / "data" / "prefs.json", "{}\n")

    assert trace.events == [
        ("fsync", tmp_path / "data" / "prefs.json.tmp"),
        ("replace", tmp_path / "data" / "prefs.json"),
        ("fsync", tmp_path / "data"),
    ]
    assert trace.closed == [tmp_path / "data"]


def test_atomic_write_text_fsyncs_each_directory_it_creates(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A created directory's entry lives in its parent, so creating a/b fsyncs
    tmp_path (for a) and a (for b) before the file's own write."""
    trace = FsyncTrace(monkeypatch)

    atomic_write_text(tmp_path / "a" / "b" / "x.json", "{}\n")

    assert trace.fsynced() == [
        tmp_path,
        tmp_path / "a",
        tmp_path / "a" / "b" / "x.json.tmp",
        tmp_path / "a" / "b",
    ]


def test_move_aside_unparseable_fsyncs_the_parent_directory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = tmp_path / "records.json"
    target.write_text("{not json")
    trace = FsyncTrace(monkeypatch)

    aside = move_aside_unparseable(target)

    assert trace.events == [("replace", aside), ("fsync", tmp_path)]


def test_unsupported_directory_fsync_warns_once_and_keeps_the_write(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Some filesystems reject fsync on a directory (EINVAL). The replace has
    already landed by then, so the write stands and the store logs one warning."""
    real_fsync = os.fsync

    def no_directory_fsync(fd: int) -> None:
        if stat.S_ISDIR(os.fstat(fd).st_mode):
            raise OSError(errno.EINVAL, "Invalid argument")
        real_fsync(fd)

    monkeypatch.setattr(os, "fsync", no_directory_fsync)
    monkeypatch.setattr(atomic, "_directory_fsync_warned", False)

    with caplog.at_level(logging.WARNING, logger="vocal_analyzer.storage.atomic"):
        atomic_write_text(tmp_path / "one.json", "1\n")
        atomic_write_text(tmp_path / "two.json", "2\n")

    assert (tmp_path / "one.json").read_text() == "1\n"
    assert (tmp_path / "two.json").read_text() == "2\n"
    assert len(caplog.records) == 1


def test_directory_fsync_io_error_propagates(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An EIO from the directory fsync means the rename may not be on disk;
    the caller must see it."""
    real_fsync = os.fsync

    def failing_directory_fsync(fd: int) -> None:
        if stat.S_ISDIR(os.fstat(fd).st_mode):
            raise OSError(errno.EIO, "Input/output error")
        real_fsync(fd)

    monkeypatch.setattr(os, "fsync", failing_directory_fsync)

    with pytest.raises(OSError, match="Input/output error"):
        atomic_write_text(tmp_path / "one.json", "1\n")
