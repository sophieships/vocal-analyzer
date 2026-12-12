"""The ``.delete-intent`` marker a job delete leaves for the orphan sweep.

``JobStore`` touches the marker inside the job directory before committing a
row deletion. A crash between that commit and directory removal leaves
evidence that a delete produced the rowless directory. The sweep reclaims
only marked directories, preserving unmarked directories after index loss.

A delete that cannot write the marker, or cannot fsync the job directory after
writing it, raises :class:`DeleteIntentError` before its row commit and leaves
the job intact: without a durable marker, a crash or a failed rename after the
commit would strand the recording's audio in a directory no sweep may reclaim.
"""

from __future__ import annotations

import contextlib
from pathlib import Path

from vocal_analyzer.storage.atomic import fsync_directory

DELETE_INTENT_FILENAME = ".delete-intent"


class DeleteIntentError(OSError):
    """A delete could not write its marker and did not run."""

    def __init__(self, job_id: str, path: Path, cause: OSError) -> None:
        super().__init__(
            f"Could not write the delete-intent marker {path} for job {job_id!r}: {cause}"
        )
        self.job_id = job_id
        self.path = path


def mark_delete_intent(job_dir: Path) -> None:
    """Touch the marker before a delete's row commit.

    Every failure path of the delete clears it again (:func:`clear_delete_intent`)
    so an aborted delete cannot pre-doom a live job. A missing directory has
    nothing on disk to strand, so it needs no marker.
    """
    marker = job_dir / DELETE_INTENT_FILENAME
    try:
        marker.touch()
        fsync_directory(job_dir)
    except FileNotFoundError:
        return
    except OSError as exc:
        raise DeleteIntentError(job_dir.name, marker, exc) from exc


def clear_delete_intent(job_dir: Path) -> None:
    """Remove the marker from a directory that is live again."""
    with contextlib.suppress(OSError):
        (job_dir / DELETE_INTENT_FILENAME).unlink(missing_ok=True)
