"""Record which paths a storage write touches, fsyncs, renames and closes, in order."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest


class FsyncTrace:
    """Spies on ``os.open``/``os.fsync``/``os.replace``/``os.rename``/``os.close``
    and ``Path.touch``.

    ``events`` lists ``("touch", path)``, ``("fsync", path)``, ``("replace", target)``
    and ``("rename", target)`` in call order, with each fsync'd descriptor resolved
    to the path it was opened on.
    ``closed`` lists the paths whose descriptors were closed with ``os.close``.
    """

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.events: list[tuple[str, Path]] = []
        self.closed: list[Path] = []
        self._paths: dict[int, Path] = {}
        real_open, real_fsync = os.open, os.fsync
        real_replace, real_close = os.replace, os.close
        real_rename, real_touch = os.rename, Path.touch

        def spy_open(path: os.PathLike[str] | str, flags: int, *args: int, **kwargs: int) -> int:
            fd = real_open(path, flags, *args, **kwargs)
            self._paths[fd] = Path(path)
            return fd

        def spy_fsync(fd: int) -> None:
            self.events.append(("fsync", self._paths[fd]))
            real_fsync(fd)

        def spy_replace(src: os.PathLike[str] | str, dst: os.PathLike[str] | str) -> None:
            real_replace(src, dst)
            self.events.append(("replace", Path(dst)))

        def spy_rename(src: os.PathLike[str] | str, dst: os.PathLike[str] | str) -> None:
            real_rename(src, dst)
            self.events.append(("rename", Path(dst)))

        def spy_touch(path: Path, *args: Any, **kwargs: Any) -> None:
            real_touch(path, *args, **kwargs)
            self.events.append(("touch", path))

        def spy_close(fd: int) -> None:
            real_close(fd)
            self.closed.append(self._paths[fd])

        monkeypatch.setattr(os, "open", spy_open)
        monkeypatch.setattr(os, "fsync", spy_fsync)
        monkeypatch.setattr(os, "replace", spy_replace)
        monkeypatch.setattr(os, "rename", spy_rename)
        monkeypatch.setattr(os, "close", spy_close)
        monkeypatch.setattr(Path, "touch", spy_touch)

    def fsynced(self) -> list[Path]:
        return [path for kind, path in self.events if kind == "fsync"]
