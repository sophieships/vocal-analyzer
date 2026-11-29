"""Keep benchmark corpus files on a self-hosted runner's disk between jobs.

usage: ci_corpus_store.py restore|save KEY PATH [PATH ...]

``restore`` copies the files stored under KEY into each PATH, and ``save`` copies the
files in each PATH back. Each PATH is relative to the working directory. KEY names one
set of sources (``vocal_analyzer.benchmark_reader.paths.corpus_cache_key``), so a store never mixes the files
of two source sets.

A file enters the store under a ``.tmp`` name and is renamed once it is complete, and
both directions leave ``.tmp`` files out: a job that restores while another job saves
reads whole files only, and a download that a cancelled job left unfinished is not kept.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

STORE_ENV = "VOCAL_ANALYZER_CORPUS_STORE"


def store_root() -> Path:
    configured = os.environ.get(STORE_ENV)
    if configured:
        return Path(configured)
    return Path.home() / ".cache" / "vocal-analyzer" / "benchmarks" / "store"


def _settled_files(directory: Path) -> list[Path]:
    return sorted(
        path
        for path in directory.rglob("*")
        if path.is_file() and not path.is_symlink() and path.suffix != ".tmp"
    )


def _same_file(source: Path, destination: Path) -> bool:
    if not destination.is_file():
        return False
    left, right = source.stat(), destination.stat()
    return left.st_size == right.st_size and left.st_mtime_ns == right.st_mtime_ns


def copy_tree(source: Path, destination: Path) -> int:
    """Copy each settled file that ``destination`` lacks or holds differently."""
    copied = 0
    for path in _settled_files(source):
        target = destination / path.relative_to(source)
        if _same_file(path, target):
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            delete=False, dir=target.parent, prefix=f"{target.name}.", suffix=".tmp"
        ) as handle:
            temporary = Path(handle.name)
        try:
            shutil.copy2(path, temporary)
            temporary.replace(target)
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
        copied += 1
    return copied


def main(argv: list[str]) -> int:
    if len(argv) < 3 or argv[0] not in {"restore", "save"}:
        print(__doc__, file=sys.stderr)
        return 2
    action, key, *paths = argv
    if not key or Path(key).name != key:
        print(f"KEY must be one path component, got {key!r}", file=sys.stderr)
        return 2
    for raw in paths:
        relative = Path(raw)
        if relative.is_absolute() or ".." in relative.parts:
            print(f"PATH must stay inside the working directory, got {raw!r}", file=sys.stderr)
            return 2
        stored = store_root() / key / relative
        source, destination = (stored, relative) if action == "restore" else (relative, stored)
        copied = copy_tree(source, destination) if source.is_dir() else 0
        print(f"{action} {key} {raw}: {copied} files copied")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
