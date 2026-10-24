"""Deferred removal of job directories through ``<id>.deleting-<nonce>`` trash.

A directory being removed is first renamed to ``<id>.deleting-<nonce>``, the
exact suffix shape of :data:`TRASH_SUFFIX_RE`, so trash detection never
misreads an unlucky caller-provided id. ``.delete-tombstones`` is the staging
queue retired by the row-first delete redesign; the orphan sweep reclaims it,
restore-aware, on upgrade (:func:`reclaim_legacy_tombstones`).
"""

from __future__ import annotations

import contextlib
import logging
import re
import shutil
import uuid
from base64 import urlsafe_b64decode
from collections.abc import Callable
from pathlib import Path

from vocal_analyzer.storage.atomic import fsync_directory
from vocal_analyzer.storage.delete_intent import clear_delete_intent

logger = logging.getLogger(__name__)

TRASH_INFIX = ".deleting-"
TRASH_SUFFIX_RE = re.compile(r"\.deleting-[0-9a-f]{8}$")
LEGACY_TOMBSTONE_DIRNAME = ".delete-tombstones"


def remove_job_dir(job_dir: Path, row_exists: Callable[[str], bool]) -> None:
    """Move a reclaimed directory aside, re-check the row, then remove it.

    The rename-then-recheck closes the window between a committed row
    delete and the (potentially slow) ``rmtree``: if a ``create`` claimed
    the same id again in that window, the row exists again by the time we
    look, and the directory is handed back instead of destroyed. Trash
    names cannot collide with job ids (ids never contain a dot), and
    half-finished trash is reclaimed unconditionally by the sweep.
    """
    trash = job_dir.with_name(job_dir.name + TRASH_INFIX + uuid.uuid4().hex[:8])
    try:
        job_dir.rename(trash)
    except FileNotFoundError:
        return
    except OSError:
        logger.warning(
            "Deferred cleanup of deleted job artifacts at %s; the orphan "
            "sweep will retry.",
            job_dir,
            exc_info=True,
        )
        return
    recreated = row_exists(job_dir.name)
    if recreated:
        # The id was re-created between the row delete and the rename.
        # Hand the directory back (and clear the intent marker so an
        # aborted delete cannot pre-doom the recreated job); if the new
        # job already recreated its own directory the rename fails and
        # the moved copy is stale trash for the sweep.
        try:
            trash.rename(job_dir)
            clear_delete_intent(job_dir)
        except OSError:
            logger.warning(
                "Job %s was recreated mid-cleanup; leaving the stale copy "
                "at %s for the orphan sweep.",
                job_dir.name,
                trash,
            )
    # After the re-check, so an fsync error cannot skip a hand-back.
    fsync_directory(job_dir.parent)
    if not recreated:
        remove_trash(trash)


def remove_trash(path: Path) -> None:
    try:
        shutil.rmtree(path)
    except FileNotFoundError:
        pass
    except OSError:
        logger.warning(
            "Deferred cleanup of %s; the orphan sweep will retry.",
            path,
            exc_info=True,
        )


def legacy_tombstone_job_id(name: str) -> str | None:
    """Decode ``v1-<nonce>-<urlsafe-b64 id>`` tombstone names; None if not one."""
    try:
        version, token, encoded = name.split("-", 2)
    except ValueError:
        return None
    if version != "v1" or len(token) != 32 or not encoded:
        return None
    if any(char not in "0123456789abcdef" for char in token):
        return None
    try:
        padding = "=" * (-len(encoded) % 4)
        return urlsafe_b64decode(encoded + padding).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return None


def reclaim_legacy_tombstones(
    queue: Path, row_exists: Callable[[str], bool], jobs_dir: Path
) -> None:
    """One-time migration for the retired ``.delete-tombstones`` queue.

    Installs that predate row-first deletion renamed job directories into
    this queue while deleting. An entry whose job row still exists and
    whose live directory is missing is an interrupted pre-upgrade delete
    — its rename is undone so the indexed job keeps its only copy of the
    artifacts. Every other entry belongs to a delete whose row commit
    succeeded; it is removed, and the queue directory itself goes once
    empty.
    """
    try:
        entries = tuple(queue.iterdir())
    except OSError:
        logger.warning("Could not inspect the retired deletion queue.", exc_info=True)
        return
    for path in entries:
        job_id = legacy_tombstone_job_id(path.name)
        if job_id is not None:
            job_dir = jobs_dir / job_id
            if row_exists(job_id) and not job_dir.exists():
                try:
                    path.rename(job_dir)
                except OSError:
                    logger.warning(
                        "Could not restore %s from the retired deletion "
                        "queue; leaving it in place.",
                        job_id,
                        exc_info=True,
                    )
                    continue
                fsync_directory(jobs_dir)
                fsync_directory(queue)
                logger.warning(
                    "Restored job %s from the retired deletion queue "
                    "(a pre-upgrade delete never committed).",
                    job_id,
                )
                continue
        remove_trash(path)
    with contextlib.suppress(OSError):
        queue.rmdir()
