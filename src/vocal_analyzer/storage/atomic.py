"""Crash-safe, cross-platform helpers for persisting small user-data files.

The public helpers here are the single home for patterns that were
previously duplicated (or missing) across the codebase:

- :func:`atomic_write_text` — write a whole file so a crash or full disk
  mid-write can never leave a truncated/unparsable file in place, and an OS
  crash after it returns keeps the rename. Callers in
  ``config.py`` and ``web/preferences.py`` route their saves through it; the
  same tmp-file + ``os.replace`` pattern was already open-coded in
  ``storage/job_storage.py`` and ``storage/enrollments.py``.
- :func:`fsync_directory` and :func:`mkdir_durable` — make a rename or a new
  directory entry durable by fsyncing the directory that holds it.
- :func:`locked_file` — a process-local and OS-level advisory lock for the
  read-modify-write cycles around those files, with both a POSIX (``fcntl``) and
  a Windows (``msvcrt``) implementation so concurrent writers are serialized on
  every platform rather than silently last-write-wins off POSIX.
- :func:`try_lock_root` — the non-blocking lock that keeps an index rebuild
  from running under a live server on the same data root.
- :func:`read_json_for_rewrite` and :func:`move_aside_unparseable` — the strict
  read inside that cycle, so a rewrite never replaces a file it could not read
  or parse.
"""

from __future__ import annotations

import contextlib
import errno
import json
import logging
import os
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from typing import IO, Any, TypeVar

logger = logging.getLogger(__name__)

_JsonT = TypeVar("_JsonT", list[Any], dict[str, Any])

# One process-local lock guards every ``locked_file`` hold in this interpreter;
# the OS-level file lock guards against other processes. The file lock alone is
# not enough in-process: POSIX ``flock`` is per-open-file-description and does
# not block a second thread in the same process that opens the lock file again.
_PROCESS_LOCK = Lock()

# Filesystems that cannot fsync a directory are warned about once per process.
_directory_fsync_warned = False


def fsync_directory(path: Path) -> None:
    """Flush ``path``'s entries, so a rename or creation inside it survives an OS crash.

    Directory fsync is unsupported on Windows (a directory cannot be opened as a
    file) and on some filesystems (``EINVAL``/``EBADF``). The write it follows has
    already succeeded there, so that case logs one warning per process.
    """
    global _directory_fsync_warned
    if os.name == "nt":  # pragma: no cover - exercised only on Windows runners
        return
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    except OSError as exc:
        if exc.errno not in (errno.EINVAL, errno.EBADF):
            raise
        if not _directory_fsync_warned:
            _directory_fsync_warned = True
            logger.warning(
                "This filesystem cannot fsync directories (%s); renames and new "
                "directories under %s may not survive an OS crash.",
                exc,
                path,
            )
    finally:
        os.close(fd)


def mkdir_durable(path: Path) -> None:
    """Create ``path`` and missing parents, fsyncing the parent of each one created."""
    missing: list[Path] = []
    level = path
    while not level.is_dir():
        missing.append(level)
        level = level.parent
    path.mkdir(parents=True, exist_ok=True)
    for created in reversed(missing):
        fsync_directory(created.parent)


def atomic_write_text(
    path: Path,
    body: str,
    *,
    encoding: str = "utf-8",
    create_parent: bool = True,
    file_mode: int | None = None,
) -> None:
    """Write ``body`` to ``path`` atomically.

    Writes to a sibling temp file in the *same directory* (so ``os.replace`` is a
    same-filesystem rename, which is atomic), flushes and ``fsync``s it, then
    replaces ``path`` in one step and fsyncs the parent directory so the rename is
    durable. A crash or full disk before the replace leaves the previous ``path``
    untouched; the temp file is removed on any failure.

    The temp file lives beside the target (``<name>.tmp``) rather than in a
    system temp dir precisely so the final rename stays on one filesystem.
    ``create_parent=False`` makes ownership deletion authoritative (the write
    fails instead of recreating a removed directory). ``file_mode`` pins a
    sensitive file's permissions on both creation and replacement; omitted
    callers preserve an existing target's mode or use normal umask creation.
    """
    if create_parent:
        mkdir_durable(path.parent)
    elif not path.parent.is_dir():
        raise FileNotFoundError(path.parent)
    tmp = path.with_name(path.name + ".tmp")
    try:
        existing_mode: int | None = stat.S_IMODE(path.stat().st_mode)
    except FileNotFoundError:
        # Match normal text-file creation: let the process umask narrow 0666.
        existing_mode = None
    # An explicit ``file_mode`` must win at creation time, not only after the
    # write: a sensitive payload must never hit disk at a more permissive
    # mode, even transiently. ``os.open`` applies its mode only when it
    # CREATES the file, so a stale temp left by an interrupted earlier write
    # would keep its old (possibly permissive) mode through the O_TRUNC —
    # remove it first so the open always creates.
    with contextlib.suppress(OSError):
        tmp.unlink(missing_ok=True)
    create_mode = (
        file_mode
        if file_mode is not None
        else (existing_mode if existing_mode is not None else 0o666)
    )
    try:
        # Open with a real fd so the data is fsync'd before the rename.
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, create_mode)
        try:
            if file_mode is not None and hasattr(os, "fchmod"):
                # Belt for the unlink above failing (e.g. no directory write
                # permission): if the open reused a stale permissive inode,
                # narrow it before a single sensitive byte is written.
                os.fchmod(fd, file_mode)
            # fdopen takes ownership of fd; the ``with`` then closes it exactly
            # once. If fdopen itself raises, ownership never transfers, so close
            # the raw fd here to avoid a leak.
            handle = os.fdopen(fd, "w", encoding=encoding)
        except BaseException:
            os.close(fd)
            raise
        with handle:
            handle.write(body)
            handle.flush()
            os.fsync(handle.fileno())
        if file_mode is not None:
            # An explicit desired mode is authoritative even when replacing a
            # legacy target or a permissive stale sibling temp.
            tmp.chmod(file_mode)
        elif existing_mode is not None:
            # Preserve the existing target's permissions across replacement.
            # Path chmod is cross-platform unlike fchmod.
            tmp.chmod(existing_mode)
        os.replace(tmp, path)
        fsync_directory(path.parent)
    except BaseException:
        # A truncated temp file (or a failed replace) must not linger as a stale
        # ``<name>.tmp``. Suppress any error from the cleanup so it can never
        # replace the real failure (e.g. a disk-full OSError from fsync) as the
        # surfaced exception.
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)
        raise


@contextmanager
def locked_file(path: Path) -> Iterator[None]:
    """Hold a process-local and OS-level exclusive lock for ``path``.

    Serializes read-modify-write cycles on a small user-data file both within
    this process (a module-level :class:`threading.Lock`) and across processes
    (an advisory lock on a sibling ``<name>.lock`` file). The OS lock uses
    ``fcntl.flock`` on POSIX and ``msvcrt.locking`` on Windows, so concurrent
    writers are serialized on both rather than racing to last-write-wins off
    POSIX.
    """
    lock_path = path.with_name(path.name + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with _PROCESS_LOCK, lock_path.open("w") as lock_file_handle:
        fileno = lock_file_handle.fileno()
        if os.name == "nt":  # pragma: no cover - exercised only on Windows runners
            import msvcrt

            # Lock one byte; the lock file is otherwise unused as storage. A
            # zero-length file cannot be locked, so ensure at least one byte.
            lock_file_handle.write("\0")
            lock_file_handle.flush()
            lock_file_handle.seek(0)
            # ``msvcrt`` only resolves on Windows; mypy on the POSIX CI host
            # cannot see its attributes, so these are ignored there.
            msvcrt.locking(fileno, msvcrt.LK_LOCK, 1)  # type: ignore[attr-defined]
            try:
                yield
            finally:
                lock_file_handle.seek(0)
                msvcrt.locking(fileno, msvcrt.LK_UNLCK, 1)  # type: ignore[attr-defined]
        elif os.name == "posix":
            import fcntl

            fcntl.flock(fileno, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(fileno, fcntl.LOCK_UN)
        else:  # pragma: no cover - exotic platform without flock/msvcrt
            # No OS-level file lock available; the process-local lock still
            # serializes threads in this interpreter.
            yield


def try_lock_root(root: Path, *, shared: bool) -> IO[str] | None:
    """Lock ``<root>/server.lock`` without waiting; None when another holder conflicts.

    A server holds the lock shared while it runs and an index rebuild holds it
    exclusive, so a rebuild never runs under a live server. Closing the returned
    handle releases it. ``msvcrt`` has only exclusive locks, so on Windows
    ``shared`` is ignored and a second server on the same root is refused too.
    Unlike :func:`locked_file` it does not take ``_PROCESS_LOCK``: the hold lasts
    a server's lifetime, and an in-process holder must conflict like any other.
    """
    root.mkdir(parents=True, exist_ok=True)
    handle = (root / "server.lock").open("a+")
    if os.name == "nt":  # pragma: no cover - exercised only on Windows runners
        import msvcrt

        if handle.tell() == 0:
            handle.write("\0")
            handle.flush()
        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)  # type: ignore[attr-defined]
        except OSError:
            handle.close()
            return None
    elif os.name == "posix":
        import fcntl

        mode = fcntl.LOCK_SH if shared else fcntl.LOCK_EX
        try:
            fcntl.flock(handle.fileno(), mode | fcntl.LOCK_NB)
        except BlockingIOError:
            handle.close()
            return None
    return handle


def read_json_for_rewrite(path: Path, top_level: type[_JsonT]) -> tuple[_JsonT | None, bool]:
    """Parsed JSON of the file a locked write is about to replace.

    Returns ``(data, unparseable)``. ``data`` is ``None`` when the file does
    not exist or is unparseable: it does not decode as UTF-8, does not parse,
    or its top level is not ``top_level``. A read error (EACCES, EIO)
    propagates so the caller refuses the write and the file stays as it is.
    Before replacing an unparseable file, the caller moves it aside with
    :func:`move_aside_unparseable` so the rewrite cannot destroy what it holds.
    """
    try:
        body = path.read_bytes()
    except FileNotFoundError:
        return None, False
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None, True
    if isinstance(data, top_level):
        return data, False
    return None, True


def move_aside_unparseable(path: Path) -> Path:
    """Rename ``path`` to ``<name>.corrupt-<UTC timestamp>`` and return the new path."""
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    aside = path.with_name(f"{path.name}.corrupt-{stamp}")
    os.replace(path, aside)
    fsync_directory(path.parent)
    logger.warning("Could not parse %s; moved it to %s.", path, aside)
    return aside
