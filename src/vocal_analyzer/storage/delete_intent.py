"""The ``.delete-intent`` marker a job delete leaves for the orphan sweep.

``JobStore.delete()`` and ``JobStore.delete_if_status()`` touch the marker
inside the job directory before their row commit, so the crash window between
that commit and the directory's removal still leaves positive evidence that a
delete produced the rowless directory. The sweep reclaims a rowless directory
only when it carries the marker; a lost index leaves unmarked directories,
which are never swept.
"""

from __future__ import annotations

import contextlib
from pathlib import Path

DELETE_INTENT_FILENAME = ".delete-intent"


def mark_delete_intent(job_dir: Path) -> None:
    """Touch the marker before a delete's row commit.

    Every failure path of the delete clears it again (:func:`clear_delete_intent`)
    so an aborted delete cannot pre-doom a live job.
    """
    with contextlib.suppress(OSError):
        (job_dir / DELETE_INTENT_FILENAME).touch()


def clear_delete_intent(job_dir: Path) -> None:
    """Remove the marker from a directory that is live again."""
    with contextlib.suppress(OSError):
        (job_dir / DELETE_INTENT_FILENAME).unlink(missing_ok=True)
