"""Storage migration command."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import typer
from platformdirs import user_data_dir

from vocal_analyzer.cli.display import console
from vocal_analyzer.models.session import SCHEMA_VERSION as SESSION_SCHEMA_VERSION
from vocal_analyzer.storage.jobs import Job, JobStore

WEB_SCHEMA_VERSION = "2"
DEFAULT_DATA_DIR = Path(user_data_dir("vocal-analyzer"))
DEFAULT_FILE = DEFAULT_DATA_DIR / "history.json"
DEFAULT_SESSIONS_ROOT = DEFAULT_DATA_DIR / "sessions"


@dataclass(frozen=True)
class MigrationSummary:
    history_upgraded: int = 0
    web_results_upgraded: int = 0
    jobs_indexed: int = 0
    errors: tuple[str, ...] = ()


def _read_history(path: Path) -> list[dict]:
    if not path.exists() or not path.read_text().strip():
        return []
    payload = json.loads(path.read_text())
    if not isinstance(payload, list):
        raise ValueError(f"{path} must contain a JSON list")
    return [dict(row) for row in payload if isinstance(row, dict)]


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
        backup.unlink(missing_ok=True)
        path.replace(backup)
        backups.append((path, backup))
    return backups


def _restore_job_db_files(backups: list[tuple[Path, Path]]) -> None:
    _unlink_job_db_files(backups[0][0].parent)
    for path, backup in backups:
        if backup.exists():
            backup.replace(path)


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
    history_upgraded = 0
    web_results_upgraded = 0
    errors: list[str] = []
    try:
        history_rows = _read_history(history_path)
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
        root = jobs_root or history_path.parent
        backups = _backup_job_db_files(root)
        try:
            _unlink_job_db_files(root)
            store = JobStore(root)
        except Exception as exc:
            errors.append(f"jobs.db: {exc}")
            if backups:
                restored = ", ".join(original.name for original, _backup in backups)
                _restore_job_db_files(backups)
                backups = []
                errors.append(
                    "jobs.db: restored original database files from backup "
                    f"after the rebuild failed ({restored})"
                )
            store = None
        indexed_ids: set[str] = set()
        if store is not None:
            for row in history_rows:
                try:
                    session_id = row.get("id")
                    if not isinstance(session_id, str) or not session_id:
                        continue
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
                            row.get("label") or Path(row.get("file_path") or "").name or session_id
                        ),
                    ).with_updates(
                        status="done",
                        phase="done",
                        message="Migrated from saved session",
                        created_at=timestamp,
                        updated_at=timestamp,
                        result=result,
                    )
                    store.create(job)
                    indexed_ids.add(job.id)
                    jobs_indexed += 1
                except Exception as exc:
                    errors.append(f"history row {row.get('id', '<missing>')}: {exc}")

            for job_path in sorted((root / "jobs").glob("*/job.json")):
                job_id = job_path.parent.name
                if job_id in indexed_ids:
                    continue
                try:
                    stored_job = store.get(job_id)
                    if stored_job is None:
                        continue
                    store.create(stored_job)
                    indexed_ids.add(job_id)
                    jobs_indexed += 1
                except Exception as exc:
                    errors.append(f"{job_path}: {exc}")
        if backups:
            if errors:
                _restore_job_db_files(backups)
            else:
                _drop_job_db_backups(backups)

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
        help="Rebuild jobs.db from stored session blobs.",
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
