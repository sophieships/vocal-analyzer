"""Storage migration command."""

from __future__ import annotations

import json
import shutil
import sqlite3
from dataclasses import dataclass
from pathlib import Path

import typer

from vocal_analyzer.cli.display import console
from vocal_analyzer.models.session import SCHEMA_VERSION as SESSION_SCHEMA_VERSION
from vocal_analyzer.storage import deleted_jobs
from vocal_analyzer.storage.atomic import try_lock_root
from vocal_analyzer.storage.delete_intent import clear_delete_intent
from vocal_analyzer.storage.job_rows import Job, UnsupportedSchemaVersionError
from vocal_analyzer.storage.job_trash import TRASH_SUFFIX_RE
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.storage.legacy_history import read_legacy_history
from vocal_analyzer.storage.paths import DEFAULT_DATA_ROOT

WEB_SCHEMA_VERSION = "2"
# Compatibility alias retained for callers/tests that supply migration paths.
DEFAULT_DATA_DIR = DEFAULT_DATA_ROOT
DEFAULT_FILE = DEFAULT_DATA_DIR / "history.json"
DEFAULT_SESSIONS_ROOT = DEFAULT_DATA_DIR / "sessions"

# Exceptions expected while indexing individual history rows / job blobs.
# Anything else is a code bug and escapes to the rollback guard in
# migrate_storage instead of being mislabeled as a data problem.
_INDEXING_ERRORS = (
    OSError,
    TypeError,
    ValueError,
    sqlite3.Error,
    UnsupportedSchemaVersionError,
)


@dataclass(frozen=True)
class MigrationSummary:
    """Counts of what actually persisted; ``jobs_indexed`` is 0 after a rollback."""

    history_upgraded: int = 0
    web_results_upgraded: int = 0
    jobs_indexed: int = 0
    errors: tuple[str, ...] = ()


def _unlink_job_db_files(root: Path) -> None:
    for suffix in ("", "-wal", "-shm"):
        (root / f"jobs.db{suffix}").unlink(missing_ok=True)


def _backup_job_db_files(root: Path) -> list[tuple[Path, Path]]:
    backups: list[tuple[Path, Path]] = []
    for suffix in ("", "-wal", "-shm"):
        path = root / f"jobs.db{suffix}"
        if not path.exists():
            continue
        backup = path.with_name(f"{path.name}.bak")
        path.replace(backup)
        backups.append((path, backup))
    return backups


def _restore_job_db_files(backups: list[tuple[Path, Path]]) -> list[str]:
    """Put backed-up jobs.db files back in place.

    A mid-loop ``OSError`` must not abort the restore: every file gets its
    own attempt, and failures are returned as messages so the caller can
    surface them (the affected ``.bak`` file stays on disk).
    """
    failures: list[str] = []
    root = backups[0][0].parent
    for suffix in ("", "-wal", "-shm"):
        path = root / f"jobs.db{suffix}"
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            failures.append(f"{path.name}: {exc}")
    return failures + _put_back_job_db_files(backups)


def _put_back_job_db_files(backups: list[tuple[Path, Path]]) -> list[str]:
    failures: list[str] = []
    for path, backup in backups:
        if not backup.exists():
            continue
        try:
            backup.replace(path)
        except OSError as exc:
            failures.append(f"{backup.name}: {exc}")
    return failures


def _recover_interrupted_rebuild(root: Path) -> str | None:
    """Put back the original database that an interrupted rebuild left as ``.bak`` files.

    Returns an error when a ``.bak`` file is still in place afterwards; the rebuild
    must then stop, because backing up again would overwrite the original.
    """
    leftovers = [
        (root / f"jobs.db{suffix}", root / f"jobs.db{suffix}.bak")
        for suffix in ("", "-wal", "-shm")
    ]
    leftovers = [(path, backup) for path, backup in leftovers if backup.exists()]
    if not leftovers:
        return None
    if (root / "jobs.db").exists() and (root / "jobs.db.bak").exists():
        # The run had opened its new database, so every current file belongs to it.
        failures = _restore_job_db_files(leftovers)
    else:
        # The run stopped inside the backup loop: a current file without a .bak is
        # an original, and a -wal file may hold the original's latest rows.
        failures = _put_back_job_db_files(leftovers)
    if not failures:
        return None
    return (
        "jobs.db: an earlier rebuild was interrupted and its original database files "
        "could not be put back, so nothing was rebuilt; their .bak files were left in "
        f"place for manual recovery ({'; '.join(failures)})"
    )


def _report_restore_failures(failures: list[str], errors: list[str]) -> None:
    if failures:
        errors.append(
            "jobs.db: some original database files could not be put back; "
            "their .bak files were left in place for manual recovery "
            f"({'; '.join(failures)})"
        )


def _drop_job_db_backups(backups: list[tuple[Path, Path]]) -> None:
    for _path, backup in backups:
        backup.unlink(missing_ok=True)


def _audio_path_for(session_id: str, *, root: Path) -> Path | None:
    session_dir = root / session_id
    if not session_dir.is_dir():
        return None
    for child in session_dir.iterdir():
        if child.name.startswith("audio") and child.is_file():
            return child
    return None


def migrate_storage(
    *,
    history_path: Path = DEFAULT_FILE,
    sessions_root: Path = DEFAULT_SESSIONS_ROOT,
    jobs_root: Path | None = None,
    dry_run: bool = False,
    rebuild_index: bool = False,
) -> MigrationSummary:
    """Upgrade stored records in place; optionally rebuild the jobs.db index.

    A rebuild holds the data root's exclusive server lock throughout, and refuses
    without touching anything while a server holds it. It first puts back the
    original database that an interrupted rebuild left as ``.bak`` files.

    The index rebuild is all-or-nothing when a jobs.db already exists: any
    migration error restores the original database files from backup,
    discards the rebuilt index along with the job blobs created for it, and
    reports ``jobs_indexed=0`` (nothing from this run persisted). Without a
    pre-existing database there is nothing to roll back to, so a partially
    failing rebuild keeps the new store and ``jobs_indexed`` counts exactly
    the rows that persisted in it.
    """
    root = jobs_root or history_path.parent
    if not rebuild_index or dry_run:
        return _migrate(history_path, sessions_root, root, dry_run, rebuild_index)
    lock = try_lock_root(root, shared=False)
    if lock is None:
        return MigrationSummary(
            errors=(f"A Vocal Analyzer server is using {root}; stop it and run the rebuild again",)
        )
    with lock:
        return _migrate(history_path, sessions_root, root, dry_run, rebuild_index)


def _migrate(
    history_path: Path,
    sessions_root: Path,
    root: Path,
    dry_run: bool,
    rebuild_index: bool,
) -> MigrationSummary:
    history_upgraded = 0
    web_results_upgraded = 0
    errors: list[str] = []
    try:
        history_rows = read_legacy_history(history_path)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        return MigrationSummary(errors=(f"{history_path}: {exc}",))

    for row in history_rows:
        found = row.get("schema_version")
        if found != SESSION_SCHEMA_VERSION:
            if found not in (None, "1"):
                errors.append(
                    "history row "
                    f"{row.get('id', '<missing>')} has unsupported "
                    f"schema_version {found!r}"
                )
                continue
            row["schema_version"] = SESSION_SCHEMA_VERSION
            history_upgraded += 1

    if history_upgraded and not dry_run:
        history_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = history_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(history_rows, indent=2))
        tmp.replace(history_path)

    if sessions_root.exists():
        for path in sessions_root.glob("*/web_result.json"):
            try:
                payload = json.loads(path.read_text())
            except (OSError, json.JSONDecodeError) as exc:
                errors.append(f"{path}: {exc}")
                continue
            if not isinstance(payload, dict):
                errors.append(f"{path}: payload is not an object")
                continue
            found = payload.get("schema_version")
            if found == WEB_SCHEMA_VERSION:
                continue
            if found not in (None, "1"):
                errors.append(f"{path}: unsupported schema_version {found!r}")
                continue
            payload["schema_version"] = WEB_SCHEMA_VERSION
            web_results_upgraded += 1
            if not dry_run:
                tmp = path.with_suffix(".json.tmp")
                tmp.write_text(json.dumps(payload, indent=2))
                tmp.replace(path)

    jobs_indexed = 0
    if rebuild_index and not dry_run:
        stuck = _recover_interrupted_rebuild(root)
        if stuck is not None:
            errors.append(stuck)
            return MigrationSummary(
                history_upgraded=history_upgraded,
                web_results_upgraded=web_results_upgraded,
                errors=tuple(errors),
            )
        backups = _backup_job_db_files(root)
        created_job_dirs: list[Path] = []
        try:
            # No blob says which recordings the person deleted, so the rebuilt database takes
            # them from the old one; a missing, unreadable or pre-migration-3 database has none.
            try:
                deleted = deleted_jobs.read_moved_rows(backups)
            except sqlite3.Error:
                deleted = []
            store: JobStore | None
            try:
                _unlink_job_db_files(root)
                store = JobStore(root)
            except (OSError, sqlite3.Error) as exc:
                errors.append(f"jobs.db: {exc}")
                store = None
                if backups:
                    restored = ", ".join(original.name for original, _backup in backups)
                    failures = _restore_job_db_files(backups)
                    backups = []
                    if not failures:
                        errors.append(
                            "jobs.db: restored original database files from backup "
                            f"after the rebuild failed ({restored})"
                        )
                    _report_restore_failures(failures, errors)
                else:
                    try:
                        _unlink_job_db_files(root)
                    except OSError as cleanup_exc:
                        errors.append(
                            "jobs.db: failed to remove partial rebuild artifacts: "
                            f"{cleanup_exc}"
                        )
            if store is not None:
                deleted_jobs.write_rows(store.db_path, deleted)
                indexed_ids: set[str] = set()
                for row in history_rows:
                    session_id = row.get("id")
                    if not isinstance(session_id, str) or not session_id:
                        continue
                    if store.deletion_receipt(session_id).exists():
                        continue
                    job_dir = store.jobs_dir / session_id
                    job_dir_existed = job_dir.exists()
                    if (job_dir / "job.json").exists():
                        continue
                    try:
                        result = None
                        web_result_path = sessions_root / session_id / "web_result.json"
                        if web_result_path.exists():
                            result = json.loads(web_result_path.read_text())
                        audio = _audio_path_for(session_id, root=sessions_root)
                        timestamp = str(row.get("timestamp") or "")
                        job = Job.new(
                            id=session_id,
                            input={},
                            audio_path=str(audio) if audio else None,
                            filename=Path(row.get("file_path") or "").name or None,
                            label=(
                                row.get("label")
                                or Path(row.get("file_path") or "").name
                                or session_id
                            ),
                        ).with_updates(
                            status="done",
                            phase="done",
                            message="Migrated from saved session",
                            created_at=timestamp,
                            updated_at=timestamp,
                            result=result,
                        )
                        # create() runs the row through JobStore._write_row,
                        # which caches the denormalized headline columns from the
                        # result — so a rebuild also backfills them for existing
                        # sessions, retiring the session-listing blob fallback.
                        store.create(job)
                        indexed_ids.add(job.id)
                        jobs_indexed += 1
                        if not job_dir_existed:
                            created_job_dirs.append(job_dir)
                    except _INDEXING_ERRORS as exc:
                        errors.append(f"history row {session_id}: {exc}")
                        if not job_dir_existed:
                            # A failed create can leave a partial blob behind;
                            # drop it so it cannot outlive the index row it
                            # never got.
                            shutil.rmtree(job_dir, ignore_errors=True)

                for job_path in sorted((root / "jobs").glob("*/job.json")):
                    job_id = job_path.parent.name
                    if TRASH_SUFFIX_RE.search(job_id):
                        # Deferred-deletion trash awaiting its rmtree: its blob
                        # describes a job the user already deleted, and
                        # re-indexing it would resurrect an unplayable session
                        # (the next sweep removes the trash but not the row).
                        # The exact suffix shape, so an unlucky legitimate id
                        # merely containing '.deleting-' still gets rebuilt.
                        continue
                    if job_id in indexed_ids or store.deletion_receipt(job_id).exists():
                        continue
                    try:
                        # get() is row-gated and the rebuild database starts
                        # empty, so read the blob directly.
                        stored_job = store.read_job_blob(job_id)
                        if stored_job is None:
                            continue
                        store.reindex(stored_job)
                        # A rebuilt job is live again by definition: clear any
                        # stale delete-intent marker (a delete aborted by the
                        # crash that cost the index) so it cannot re-arm the
                        # sweep against a second index loss.
                        clear_delete_intent(job_path.parent)
                        indexed_ids.add(job_id)
                        jobs_indexed += 1
                    except _INDEXING_ERRORS as exc:
                        errors.append(f"{job_path}: {exc}")
        except BaseException:
            # A bug (or interrupt) escaped the handlers above. Put the
            # original database back and drop the blobs the discarded pass
            # created before propagating, so a crash cannot leave a
            # half-rebuilt store behind.
            if backups:
                _restore_job_db_files(backups)
            for job_dir in created_job_dirs:
                shutil.rmtree(job_dir, ignore_errors=True)
            raise
        if backups and errors:
            # All-or-nothing: any migration error keeps the original
            # database, so the rebuilt index and the job blobs created for
            # it are discarded and nothing from this run persists.
            failures = _restore_job_db_files(backups)
            for job_dir in created_job_dirs:
                shutil.rmtree(job_dir, ignore_errors=True)
            jobs_indexed = 0
            if not failures:
                errors.append(
                    "jobs.db: restored the original database from backup because "
                    "the rebuild hit errors; the rebuilt index was discarded and "
                    "no jobs were indexed"
                )
            _report_restore_failures(failures, errors)
        elif backups:
            _drop_job_db_backups(backups)
        if store is not None and not errors:
            store.settle_legacy_history()
    elif not dry_run and not errors and (root / "jobs.db").exists():
        JobStore(root).settle_legacy_history()

    return MigrationSummary(
        history_upgraded=history_upgraded,
        web_results_upgraded=web_results_upgraded,
        jobs_indexed=jobs_indexed,
        errors=tuple(errors),
    )


def migrate(
    dry_run: bool = typer.Option(False, "--dry-run", help="Show the plan without writing."),
    rebuild_index: bool = typer.Option(
        False,
        "--rebuild-index",
        help=(
            "Rebuild jobs.db from stored session blobs. Refuses while a server uses the "
            "data folder; a rebuild stopped partway puts the original back and finishes."
        ),
    ),
) -> None:
    """Upgrade local storage records in place."""
    summary = migrate_storage(dry_run=dry_run, rebuild_index=rebuild_index)
    console.print(f"history rows upgraded: {summary.history_upgraded}")
    console.print(f"web result blobs upgraded: {summary.web_results_upgraded}")
    console.print(f"jobs indexed: {summary.jobs_indexed}")
    if summary.errors:
        for error in summary.errors:
            console.print(f"[red]Error:[/red] {error}")
        raise typer.Exit(1)
