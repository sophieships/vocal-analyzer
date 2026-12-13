"""Backup restore and its undo for the installed app (docs/design/redesign/SETTINGS.md).

A restore adds what the data folder lacks and never replaces a recording: a session, an
unfinished analysis, a practice record or a speaker reference whose id or name is already
here (or a recording or practice record that was deleted here) is skipped. Preferences and
the scalar settings (goal, classification display, analysis defaults) are the only things
it replaces.

Every row is checked before the first change, so a backup with one bad row changes nothing.
The change itself is recorded in ``storage/restore_journal.py`` before it starts; if any step
fails, what was added is removed again and the preferences and settings are put back. Undo
does the same afterward, except that it keeps each preference section or setting changed
since the restore. A restore the process stopped part way is rolled back by
``restore_recovery.py``.
"""

from __future__ import annotations

import logging
import re
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from vocal_analyzer import config as config_file
from vocal_analyzer.config import UserConfig, load_config, save_config
from vocal_analyzer.models.edited_transcript import EditedTranscript
from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.models.speaker import sanitize_name
from vocal_analyzer.storage import deleted_jobs, restore_journal
from vocal_analyzer.storage.backup_archive import Archive, ArchiveError, copy_artifact
from vocal_analyzer.storage.edited_transcripts import save_edited_transcript
from vocal_analyzer.storage.enrollments import (
    delete_enrollment,
    list_enrollments,
    save_enrollment,
)
from vocal_analyzer.storage.job_rows import Job
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.storage.restore_journal import RestoreJournal
from vocal_analyzer.storage.session_embeddings import SessionEmbedding, save_session_embedding
from vocal_analyzer.web.audio_policy import AUDIO_MEDIA_TYPES
from vocal_analyzer.web.backup_config import (
    copy_setting,
    read_setting,
    restored_config,
    restored_preferences,
)
from vocal_analyzer.web.practice_record import PracticeRecord
from vocal_analyzer.web.practice_records import (
    add_restored_practice_records,
    coerce_practice_record,
    practice_record_ids_taken,
    remove_restored_practice_records,
)
from vocal_analyzer.web.preferences import (
    Preferences,
    load_preferences,
    save_preferences,
)

logger = logging.getLogger(__name__)

PRACTICE_PREFIX = "practice-record:"
_ID = re.compile(r"[A-Za-z0-9_-]{1,160}")
_JOB_STATUSES = ("held", "queued", "analyzing", "transcribing", "error")
_SUFFIXES = {media: suffix for suffix, media in reversed(AUDIO_MEDIA_TYPES.items())} | {
    "audio/x-wav": ".wav",
    "audio/wave": ".wav",
    "audio/x-aiff": ".aiff",
    "audio/x-flac": ".flac",
    "audio/x-m4a": ".m4a",
}
NOT_ANALYZED = {
    "code": "restored_not_analyzed",
    "message": "Restored from a backup before its analysis finished. Retry to analyze it.",
}
_KINDS = ("sessions", "unfinished_analyses", "practice_records", "speaker_references")


@dataclass
class _Recording:
    job: Job
    artifact: str | None
    suffix: str
    speaker: SessionEmbedding | None = None
    edited: EditedTranscript | None = None


@dataclass
class RestorePlan:
    """What a restore of one backup adds, skips and replaces, worked out before any change."""

    archive: Archive
    recordings: list[_Recording] = field(default_factory=list)
    practice: list[PracticeRecord] = field(default_factory=list)
    references: list[dict[str, Any]] = field(default_factory=list)
    skipped: dict[str, int] = field(default_factory=lambda: dict.fromkeys(_KINDS, 0))
    preferences: Preferences | None = None
    config: UserConfig | None = None
    replaced: list[str] = field(default_factory=list)

    def added(self) -> dict[str, int]:
        sessions = sum(item.job.status == "done" for item in self.recordings)
        return {
            "sessions": sessions,
            "unfinished_analyses": len(self.recordings) - sessions,
            "practice_records": len(self.practice),
            "speaker_references": len(self.references),
        }


def _bad(message: str) -> ArchiveError:
    return ArchiveError(f"{message} Nothing was changed.")


def _id(value: object, what: str) -> str:
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise _bad(f"The backup has a {what} with an invalid id.")
    return value


def _optional_str(value: object, what: str) -> str | None:
    if value is not None and not isinstance(value, str):
        raise _bad(f"The backup has a {what} with an invalid field.")
    return value


def _suffix(archive: Archive, artifact: str, filename: str | None) -> str:
    media = archive.artifacts[artifact].media_type.split(";")[0].strip().lower()
    if media in _SUFFIXES:
        return _SUFFIXES[media]
    suffix = Path(filename or "").suffix.lower()
    if suffix in AUDIO_MEDIA_TYPES:
        return suffix
    raise _bad(f"The backup has a recording in a format this app cannot play ({media}).")


def _session(archive: Archive, row: object) -> _Recording:
    session = row.get("session") if isinstance(row, dict) else None
    if not isinstance(row, dict) or not isinstance(session, dict):
        raise _bad("The backup has an invalid session.")
    job_id = _id(session.get("id"), "session")
    label, timestamp = session.get("label"), session.get("timestamp")
    result, artifact = session.get("result"), row.get("audioId")
    filename = _optional_str(session.get("filename"), "session")
    record_id = _optional_str(row.get("recordId"), "session")
    label = _optional_str(label, "session")
    if not isinstance(timestamp, str):
        raise _bad(f"Session {job_id} in the backup has no time.")
    # The browser keeps unnamed sessions; here a session is a job with a label.
    label = label.strip() if label and label.strip() else filename or "Restored recording"
    # A session saved without an analysis has a null result, and Recordings says so.
    audio_listed = session.get("has_audio") is isinstance(artifact, str)
    if not audio_listed or (result is not None and not isinstance(result, dict)):
        raise _bad(f"Session {job_id} in the backup is invalid.")
    try:
        if result is not None:
            AnalysisResult.from_dict(result["analysis"])
    except (KeyError, TypeError, ValueError) as exc:
        raise _bad(f"Session {job_id} in the backup has an unreadable result.") from exc
    try:
        edited = (
            None
            if row.get("editedTranscript") is None
            else EditedTranscript.from_dict(row["editedTranscript"])
        )
    except ValueError as exc:
        raise _bad(f"Session {job_id} in the backup has an unreadable edited transcript.") from exc
    job = Job(
        id=job_id,
        kind="analyze",
        status="done",
        phase="done",
        message=None,
        created_at=timestamp,
        updated_at=timestamp,
        input={"record_id": record_id} if record_id else {},
        result=result,
        label=label,
        filename=filename,
    )
    if not isinstance(artifact, str):
        return _Recording(job, None, "", edited=edited)
    return _Recording(job, artifact, _suffix(archive, artifact, filename), edited=edited)


def _unfinished(archive: Archive, row: object, now: str) -> _Recording:
    job = row.get("job") if isinstance(row, dict) else None
    provenance = row.get("provenance") if isinstance(row, dict) else None
    if not isinstance(row, dict) or not isinstance(job, dict) or not isinstance(provenance, dict):
        raise _bad("The backup has an invalid unfinished analysis.")
    job_id = _id(job.get("id"), "unfinished analysis")
    settings, artifact, error = provenance.get("settings"), row.get("audioId"), job.get("error")
    job_input: dict[str, Any] = job["input"] if isinstance(job.get("input"), dict) else {}
    if (
        row.get("sessionId") != job_id
        or job.get("status") not in _JOB_STATUSES
        or not isinstance(settings, dict)
        or not isinstance(artifact, str)
        or not isinstance(job.get("created_at"), str)
    ):
        raise _bad(f"Unfinished analysis {job_id} in the backup is invalid.")
    keep = {
        k: provenance[k] for k in ("rerun_of", "input_sha256") if isinstance(provenance.get(k), str)
    }
    if isinstance(job_input.get("record_id"), str):
        keep["record_id"] = job_input["record_id"]
    if job.get("status") == "error" and isinstance(error, dict):
        error = {"code": str(error.get("code")), "message": str(error.get("message"))}
    else:
        error = NOT_ANALYZED
    filename = _optional_str(job.get("filename"), "unfinished analysis")
    restored = Job(
        id=job_id,
        kind="analyze",
        status="error",
        phase="error",
        message=None,
        created_at=job["created_at"],
        # The errored-job retention sweep counts from updated_at, so from the restore.
        updated_at=now,
        input={**settings, **keep},
        error=error,
        label=_optional_str(job.get("label"), "unfinished analysis"),
        filename=filename,
    )
    return _Recording(restored, artifact, _suffix(archive, artifact, filename))


def _speaker_rows(settings: dict[str, Any], key: str) -> list[dict[str, Any]]:
    rows = settings.get(key, [])
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise _bad(f"The backup's {key} setting is invalid.")
    return rows


def _speaker(value: object, what: str) -> SessionEmbedding:
    try:
        return SessionEmbedding.from_dict(value)
    except (KeyError, TypeError, ValueError) as exc:
        raise _bad(f"The backup has an unreadable speaker vector for {what}.") from exc


def plan_restore(archive: Archive, store: JobStore) -> RestorePlan:
    """Check every row of ``archive`` and work out the restore; raises ``ArchiveError``."""
    manifest, plan = archive.manifest, RestorePlan(archive)
    now = datetime.now(UTC).isoformat()
    settings: dict[str, Any] = {}
    for item in manifest["settings"]:
        if not isinstance(item, dict) or not isinstance(item.get("key"), str):
            raise _bad("The backup has an invalid setting.")
        settings[item["key"]] = item.get("value")
    recordings = [_session(archive, row) for row in manifest["sessions"]]
    recordings += [_unfinished(archive, row, now) for row in manifest["jobs"]]
    ids = [item.job.id for item in recordings]
    if len(set(ids)) != len(ids):
        raise _bad("The backup lists one recording twice.")
    speakers = {
        row.get("session_id"): row.get("speaker")
        for row in _speaker_rows(settings, "speaker-embeddings")
    }
    deleted = {job_id for job_id, _at in deleted_jobs.read_rows(store.db_path)}
    available: set[str] = set()
    for item in recordings:
        job = item.job
        local = store.get(job.id)
        if (
            job.status == "done"
            and job.id not in deleted
            and (
                local is None
                or (local.created_at == job.created_at and store.has_saved_session(job.id))
            )
        ):
            available.add(job.id)
        if local is not None or job.id in deleted:
            plan.skipped["sessions" if job.status == "done" else "unfinished_analyses"] += 1
            continue
        if job.status == "done" and job.id in speakers:
            item.speaker = _speaker(speakers[job.id], f"session {job.id}")
        plan.recordings.append(item)
    records = []
    for key, value in settings.items():
        if key.startswith(PRACTICE_PREFIX):
            record = coerce_practice_record(value) if isinstance(value, dict) else None
            if record is None or record.id != key.removeprefix(PRACTICE_PREFIX):
                raise _bad(f"The backup has an unreadable practice record ({key}).")
            records.append(record)
    taken = practice_record_ids_taken([record.id for record in records])
    plan.practice = [record for record in records if record.id not in taken]
    plan.skipped["practice_records"] = len(records) - len(plan.practice)
    names = {item.name for item in list_enrollments()}
    for row in _speaker_rows(settings, "speaker-references"):
        try:
            name = sanitize_name(row.get("name"))  # type: ignore[arg-type]
        except ValueError as exc:
            raise _bad(f"The backup has a speaker reference with an invalid name: {exc}.") from exc
        if not isinstance(row.get("source_sha256"), str):
            raise _bad(f"Speaker reference {name} in the backup is invalid.")
        vector = _speaker(row.get("speaker"), f"reference {name}")
        # A reference from before speaker vectors named their model files cannot be saved.
        if name in names or vector.artifact_sha256 is None or vector.preprocessing_id is None:
            plan.skipped["speaker_references"] += 1
            continue
        names.add(name)
        created_at = row.get("created_at")
        plan.references.append(
            {
                "name": name,
                "created_at": created_at if isinstance(created_at, str) else now,
                "source_sha256": row["source_sha256"],
                "speaker": vector,
            }
        )
    old = load_preferences().to_dict()
    # Only the sections the backup carries replace this app's.
    offered = manifest["preferences"]
    backup_prefs = restored_preferences(
        {**old, **offered}, store, available if "reference_recordings" in offered else None
    )
    new = backup_prefs.to_dict()
    plan.replaced = [
        f"preferences.{key}" for key in new if key != "schema_version" and new[key] != old[key]
    ]
    plan.preferences = backup_prefs if plan.replaced else None
    current = load_config()
    config, changed = restored_config(current, settings.get("app-config"))
    plan.config = config if changed else None
    plan.replaced += [f"settings.{name}" for name in changed]
    return plan


def _apply(plan: RestorePlan, store: JobStore) -> None:
    for item in plan.recordings:
        job = item.job
        audio = store.artifact_path(job.id, f"audio{item.suffix}") if item.artifact else None
        store.create(
            job if audio is None else replace(job, audio_path=store.stored_audio_path(audio))
        )
        if audio is not None and item.artifact is not None:
            copy_artifact(plan.archive, item.artifact, audio)
        if item.speaker is not None:
            save_session_embedding(store.session_embedding_path(job.id), item.speaker)
        if item.edited is not None:
            save_edited_transcript(store, job.id, item.edited)
    add_restored_practice_records(plan.practice)
    for row in plan.references:
        vector: SessionEmbedding = row["speaker"]
        save_enrollment(
            name=row["name"],
            embedding=vector.embedding,
            embedding_model_name=vector.model_name,
            embedding_model_version=vector.model_version,
            artifact_sha256=str(vector.artifact_sha256),
            preprocessing_id=str(vector.preprocessing_id),
            source_path="backup",
            source_sha256=row["source_sha256"],
            created_at=row["created_at"],
        )
    if plan.preferences is not None:
        save_preferences(plan.preferences)
    if plan.config is not None:
        save_config(plan.config)


def _put_back_settings(journal: RestoreJournal, store: JobStore) -> list[str]:
    """Put back each name in ``journal.replaced`` that still has the value the restore
    wrote, writing each settings file at most once. Returns the names changed since, which
    are kept."""
    kept: list[str] = []
    current_prefs = load_preferences().to_dict()
    prefs = dict(current_prefs)
    current_config = load_config()
    config, values = current_config, asdict(current_config)
    for name in journal.replaced:
        kind, key = name.split(".", 1)
        if kind == "preferences":
            now = current_prefs.get(key)
            after, before = journal.preferences_after.get(key), journal.preferences_before.get(key)
        else:
            now = read_setting(key, values)
            after = read_setting(key, journal.config_after)
            before = read_setting(key, journal.config_before)
        if now == before:
            continue
        if now != after:
            kept.append(name)
        elif kind == "preferences":
            prefs[key] = before
        else:
            config = copy_setting(key, journal.config_before, config)
    restored = restored_preferences(prefs, store)
    if restored.to_dict() != current_prefs:
        save_preferences(restored)
    if not journal.config_stored and asdict(config) == journal.config_before:
        restore_journal.remove_restored_config(config_file.get_config_path())
    elif config != current_config:
        save_config(config)
    return kept


def undo_journal(journal: RestoreJournal, store: JobStore) -> dict[str, Any]:
    """Remove what ``journal`` says the restore added and put back each preference section
    and setting it replaced that still has the value the restore wrote. Returns the counts
    removed and the names from ``replaced`` that were kept."""
    removed = dict.fromkeys(("recordings", "practice_records", "speaker_references"), 0)
    for job_id in journal.jobs:
        removed["recordings"] += store.delete(job_id)
    store.sweep_orphan_job_dirs()
    removed["practice_records"] = remove_restored_practice_records(journal.practice_records)
    known = {(item.name, item.created_at) for item in list_enrollments()}
    for name, created_at in journal.references:
        if (name, created_at) in known:
            removed["speaker_references"] += delete_enrollment(name)
    restore_journal.put_back_legacy_files(journal)
    kept = _put_back_settings(journal, store)
    restore_journal.clear_journal(store.root)
    return {"removed": removed, "kept": kept}


def apply_restore(plan: RestorePlan, store: JobStore) -> None:
    """Make the change ``plan`` describes; on any failure, take back what was done. Call
    ``recover_stopped_restore`` before planning."""
    preferences, config = load_preferences().to_dict(), load_config()
    journal = RestoreJournal(
        status="applying",
        created_at=datetime.now(UTC).isoformat(),
        jobs=tuple(item.job.id for item in plan.recordings),
        practice_records=tuple(record.id for record in plan.practice),
        references=tuple((row["name"], row["created_at"]) for row in plan.references),
        replaced=tuple(plan.replaced),
        preferences_before=preferences,
        preferences_after=preferences if plan.preferences is None else plan.preferences.to_dict(),
        config_stored=config_file.get_config_path().exists(),
        config_before=asdict(config),
        config_after=asdict(config if plan.config is None else plan.config),
    )
    restore_journal.write_journal(store.root, journal)
    try:
        _apply(plan, store)
        applied = replace(journal, status="applied", applied_at=restore_journal.clock().isoformat())
        restore_journal.write_journal(store.root, applied)
    except BaseException:
        logger.exception("Backup restore failed; removing what it added.")
        undo_journal(journal, store)
        raise


def summary(plan: RestorePlan, *, dry_run: bool) -> dict[str, Any]:
    return {
        "dry_run": dry_run,
        "backup_version": cast(int, plan.archive.manifest["version"]),
        "added": plan.added(),
        "skipped": dict(plan.skipped),
        "replaced": list(plan.replaced),
    }
