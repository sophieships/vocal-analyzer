"""File access for the installed application's structured preferences."""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from vocal_analyzer.storage.atomic import (
    atomic_write_text,
    locked_file,
    move_aside_unparseable,
    read_json_for_rewrite,
)

logger = logging.getLogger(__name__)


def read_preferences(path: Path) -> dict[str, object] | None:
    """An ordinary read can use defaults even when an update must fail."""
    try:
        stored, unparseable = read_preferences_for_write(path)
    except OSError as exc:
        logger.warning("Failed to read preferences file %s (%s). Using defaults.", path, exc)
        return None
    if unparseable:
        logger.warning("Invalid preferences file %s. Using defaults.", path)
    return stored


@contextmanager
def locked_preferences(path: Path) -> Iterator[None]:
    """Keep the strict read, any write and retirement of a replaced recording together."""
    with locked_file(path):
        yield


def read_preferences_for_write(path: Path) -> tuple[dict[str, object] | None, bool]:
    """Propagate read errors before a rewrite under the preferences lock."""
    return read_json_for_rewrite(path, dict)


def write_preferences(path: Path, data: dict[str, object], *, replace_unparseable: bool) -> Path:
    body = json.dumps(data, indent=2, sort_keys=True) + "\n"
    if replace_unparseable:
        move_aside_unparseable(path)
    atomic_write_text(path, body)
    return path
