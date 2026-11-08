"""Rolling back a backup restore the process stopped part way (docs/design/redesign/SETTINGS.md).

A crash, a kill or power loss can leave ``last-restore.json`` in state ``applying``. The
server rolls it back when it starts, before it answers a request, and the next restore does
the same before planning, so a restore started after a failed one in the same process still
converges. Both use Undo's rule (``backup_restore.undo_journal``): a preference section or
setting changed since the journal was written is kept and logged.
"""

from __future__ import annotations

import logging

from vocal_analyzer.storage import restore_journal
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.web.backup_restore import undo_journal

logger = logging.getLogger(__name__)


def recover_stopped_restore(store: JobStore) -> None:
    """Take back a restore the process stopped in the middle of; a second run finds no
    journal and does nothing."""
    stopped = restore_journal.read_journal(store.root)
    if stopped is not None and stopped.status == "applying":
        outcome = undo_journal(stopped, store)
        logger.warning(
            "Rolled back a backup restore that stopped part way (started %s): removed %s; "
            "kept, because they changed since: %s",
            stopped.created_at,
            outcome["removed"],
            ", ".join(outcome["kept"]) or "nothing",
        )


def settle_restore_journal(store: JobStore) -> None:
    """Boot sweep: roll back a stopped restore, and remove an ``applied`` journal past its
    undo window, keeping what that restore added. A journal this version cannot read (one a
    newer version wrote) is logged and left for that version."""
    try:
        journal = restore_journal.read_journal(store.root)
    except ValueError:
        logger.exception(
            "Left %s in place: this version cannot read it.",
            restore_journal.journal_path(store.root),
        )
        return
    if journal is None:
        return
    if journal.status == "applying":
        recover_stopped_restore(store)
    elif journal.undo_expired(restore_journal.clock()):
        restore_journal.clear_journal(store.root)
