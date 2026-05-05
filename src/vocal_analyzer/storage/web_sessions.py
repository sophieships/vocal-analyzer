"""Durable storage for web dashboard sessions (audio files + result blobs)."""

from __future__ import annotations

import json
import logging
import os
import shutil
from pathlib import Path
from typing import Any

from platformdirs import user_data_dir

from vocal_analyzer.storage.json_storage import JsonStorage

logger = logging.getLogger(__name__)

DEFAULT_SESSIONS_ROOT = Path(user_data_dir("vocal-analyzer")) / "sessions"

# Stored-blob schema version. Bumped when the on-disk shape changes in a way
# that requires migration. The current value is the contract for new writes;
# `read_web_result` injects this value when reading legacy blobs that predate
# the field, so the rest of the app sees a uniform shape.
SCHEMA_VERSION = "1"
_LEGACY_VERSION_LOGGED: set[str] = set()


def sessions_root(root: Path | None = None) -> Path:
    return root or DEFAULT_SESSIONS_ROOT


def _validate_session_id(session_id: str) -> None:
    if "/" in session_id or "\\" in session_id or ".." in session_id:
        raise ValueError(f"Invalid session_id: {session_id!r}")


def session_dir(session_id: str, *, root: Path | None = None) -> Path:
    _validate_session_id(session_id)
    return sessions_root(root) / session_id


def write_web_session(
    session_id: str,
    source_audio: Path,
    original_filename: str,
    web_result: dict[str, Any],
    *,
    root: Path | None = None,
) -> Path:
    """Persist audio and rendered result blob for a web session."""
    dest_dir = session_dir(session_id, root=root)
    dest_dir.mkdir(parents=True, exist_ok=True)

    blob_to_write = {"schema_version": SCHEMA_VERSION, **web_result}

    try:
        ext = Path(original_filename).suffix or ".wav"
        audio_dest = dest_dir / f"audio{ext}"
        shutil.copy2(source_audio, audio_dest)

        blob_path = dest_dir / "web_result.json"
        tmp = blob_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(blob_to_write))
        os.replace(tmp, blob_path)
    except Exception:
        shutil.rmtree(dest_dir, ignore_errors=True)
        raise

    return dest_dir


def read_web_result(
    session_id: str, *, root: Path | None = None
) -> dict[str, Any] | None:
    blob = session_dir(session_id, root=root) / "web_result.json"
    if not blob.exists():
        return None
    try:
        data = json.loads(blob.read_text())
    except (json.JSONDecodeError, OSError):
        logger.exception("Corrupt or unreadable web_result.json for session %s.", session_id)
        return None
    if isinstance(data, dict) and "schema_version" not in data:
        if session_id not in _LEGACY_VERSION_LOGGED:
            logger.info(
                "Migrating in-memory: web_result.json for session %s lacks "
                "schema_version; treating as %s.",
                session_id,
                SCHEMA_VERSION,
            )
            _LEGACY_VERSION_LOGGED.add(session_id)
        data["schema_version"] = SCHEMA_VERSION
    return data


def audio_path_for(session_id: str, *, root: Path | None = None) -> Path | None:
    d = session_dir(session_id, root=root)
    if not d.exists():
        return None
    for child in d.iterdir():
        if child.name.startswith("audio"):
            return child
    return None


def delete_web_session_dir(session_id: str, *, root: Path | None = None) -> None:
    d = session_dir(session_id, root=root)
    if d.exists():
        shutil.rmtree(d)


def list_web_session_ids(*, root: Path | None = None) -> set[str]:
    r = sessions_root(root)
    if not r.exists():
        return set()
    return {p.name for p in r.iterdir() if p.is_dir()}


def enforce_retention(
    storage: JsonStorage,
    *,
    max_web_sessions: int = 50,
    root: Path | None = None,
) -> list[str]:
    """Evict oldest web sessions beyond the retention cap.

    Only sessions that have a sessions/<id>/ directory are counted and
    evicted, so CLI-only history rows are never touched.
    """
    web_ids = list_web_session_ids(root=root)
    if len(web_ids) <= max_web_sessions:
        return []

    all_sessions = storage.list_sessions()
    web_sessions = [s for s in all_sessions if s.id in web_ids]
    # list_sessions returns newest-first; reverse for oldest-first eviction
    web_sessions.reverse()

    to_evict = len(web_sessions) - max_web_sessions
    evicted: list[str] = []
    for session in web_sessions[:to_evict]:
        try:
            delete_web_session_dir(session.id, root=root)
            storage.delete_session(session.id)
            evicted.append(session.id)
            logger.info("Evicted web session %s (retention cap %d).", session.id, max_web_sessions)
        except Exception:
            logger.exception("Failed to evict session %s; skipping.", session.id)
    return evicted
