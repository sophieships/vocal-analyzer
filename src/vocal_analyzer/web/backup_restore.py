"""Installed backup restore and undo (docs/design/redesign/SETTINGS.md)."""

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
from vocal_analyzer.storage.backup_archive import (
    Archive,
    ArchiveError,
    copy_artifact,
    rerun_request_time,
)
from vocal_analyzer.storage.edited_transcripts import save_edited_transcript
from vocal_analyzer.storage.enrollments import (
    delete_enrollment,
    list_enrollments,
    save_enrollment,
)
from vocal_analyzer.storage.job_rows import Job
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.storage.preferences import locked_preferences
from vocal_analyzer.storage.restore_journal import RestoreJournal
from vocal_analyzer.storage.session_embeddings import SessionEmbedding, save_session_embedding
from vocal_analyzer.web import preferences
from vocal_analyzer.web.audio_policy import AUDIO_MEDIA_TYPES
from vocal_analyzer.web.backup_config import (
    preference_changes,
    preferences_for_write,
    put_back_settings,
    restored_config,
)
from vocal_analyzer.web.jobs_api import JOB_CONTEXT_KEYS
from vocal_analyzer.web.practice_record import PracticeRecord
from vocal_analyzer.web.practice_records import (
    add_restored_practice_records,
    coerce_practice_record,
    practice_record_ids_taken,
    remove_restored_practice_records,
)
from vocal_analyzer.web.preferences import (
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
    available: set[str] = field(default_factory=set)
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


def _unfinished(
    archive: Archive, row: object, now: str, available: dict[str, str | None]
) -> _Recording:
    job = row.get("job") if isinstance(row, dict) else None
    provenance = row.get("provenance") if isinstance(row, dict) else None
    if not isinstance(row, dict) or not isinstance(job, dict) or not isinstance(provenance, dict):
        raise _bad("The backup has an invalid unfinished analysis.")
    job_id = _id(job.get("id"), "unfinished analysis")
    timestamp = job.get("timestamp", job.get("created_at"))
    settings, artifact, error = provenance.get("settings"), row.get("audioId"), job.get("error")
    job_input: dict[str, Any] = job["input"] if isinstance(job.get("input"), dict) else {}
    if (
        row.get("sessionId") != job_id
        or job.get("status") not in _JOB_STATUSES
        or not isinstance(settings, dict)
        or not isinstance(artifact, str)
        or not isinstance(job.get("created_at"), str)
        or not isinstance(timestamp, str)
    ):
        raise _bad(f"Unfinished analysis {job_id} in the backup is invalid.")
    keep = {k: v for k, v in settings.items() if k not in JOB_CONTEXT_KEYS}
    source, digest = provenance.get("rerun_of"), provenance.get("input_sha256")
    # A retry inherits Practice ownership and edits only through its verified source.
    stored = archive.artifacts[artifact].sha256
    requested_at = rerun_request_time(row) if isinstance(source, str) else None
    if isinstance(source, str) and available.get(source) == stored:
        keep.update(rerun_of=source, rerun_sha256=stored, rerun_state="pending")
        if requested_at is not None:
            keep["requested_at"] = requested_at
        if job_input.get("transcript_source") in ("edited", "whisper"):
            keep["transcript_source"] = job_input["transcript_source"]
    if "rerun_of" in keep or isinstance(digest, str):
        keep["input_sha256"] = digest if isinstance(digest, str) else None
    if source is None and isinstance(job_input.get("record_id"), str):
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
        created_at=timestamp,
        # The errored-job retention sweep counts from updated_at, so from the restore.
        updated_at=now,
        input=keep,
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
    speakers = {
        row.get("session_id"): row.get("speaker")
        for row in _speaker_rows(settings, "speaker-embeddings")
    }
    deleted = {job_id for job_id, _at in deleted_jobs.read_rows(store.db_path)}
    available: dict[str, str | None] = {}
    ids = []
    for row in manifest["sessions"]:
        item = _session(archive, row)
        job = item.job
        ids.append(job.id)
        local = store.get(job.id)
        span = archive.artifacts.get(item.artifact) if item.artifact else None
        digest = span.sha256 if span and span.length else None
        if local is not None or job.id in deleted:
            if (
                local is not None
                and job.id not in deleted
                and digest
                and local.created_at == job.created_at
                and store.has_saved_session(job.id)
                and store.audio_sha256(local) == digest
            ):
                available[job.id] = digest
            plan.skipped["sessions"] += 1
            continue
        available[job.id] = digest
        if job.id in speakers:
            item.speaker = _speaker(speakers[job.id], f"session {job.id}")
        plan.recordings.append(item)
    for row in manifest["jobs"]:
        item = _unfinished(archive, row, now, available)
        ids.append(item.job.id)
        if item.job.id in deleted or store.get(item.job.id) is not None:
            plan.skipped["unfinished_analyses"] += 1
        else:
            plan.recordings.append(item)
    if len(set(ids)) != len(ids):
        raise _bad("The backup lists one recording twice.")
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
    preview, plan.replaced = preference_changes(
        load_preferences(), manifest["preferences"], store, available
    )
    plan.available = set(preview.reference_recordings.values()).intersection(available)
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


def undo_journal(journal: RestoreJournal, store: JobStore) -> dict[str, Any]:
    """Undo the additions and revert settings that still have their restored values."""
    removed = dict.fromkeys(("recordings", "practice_records", "speaker_references"), 0)
    for job_id in journal.jobs:
        removed["recordings"] += store.delete(job_id)
    store.sweep_orphan_job_dirs()
    removed["practice_records"] = remove_restored_practice_records(journal.practice_records)
    known = {(item.name, item.created_at) for item in list_enrollments()}
    for name, created_at in journal.references:
        if (name, created_at) in known:
            removed["speaker_references"] += delete_enrollment(name)
    with locked_preferences(preferences.get_preferences_path()):
        restore_journal.put_back_legacy_files(journal)
        kept = put_back_settings(journal, store)
    restore_journal.clear_journal(store.root)
    return {"removed": removed, "kept": kept}


def apply_restore(plan: RestorePlan, store: JobStore) -> None:
    """Make the change ``plan`` describes; on any failure, take back what was done. Call
    ``recover_stopped_restore`` before planning."""
    before, config = load_preferences().to_dict(), load_config()
    journal = RestoreJournal(
        status="applying",
        created_at=datetime.now(UTC).isoformat(),
        jobs=tuple(item.job.id for item in plan.recordings),
        practice_records=tuple(record.id for record in plan.practice),
        references=tuple((row["name"], row["created_at"]) for row in plan.references),
        replaced=tuple(plan.replaced),
        preferences_before=before,
        preferences_after=before,
        config_stored=config_file.get_config_path().exists(),
        config_before=asdict(config),
        config_after=asdict(config if plan.config is None else plan.config),
    )
    restore_journal.write_journal(store.root, journal)
    try:
        _apply(plan, store)
        # The backup mutex precedes the preferences lock. Audio copies and Practice
        # writes run outside this lock, so the preview can already be stale.
        path = preferences.get_preferences_path()
        with locked_preferences(path):
            current, malformed = preferences_for_write()
            available = {key for key in plan.available if store.has_saved_session(key)}
            merged, changed = preference_changes(
                current, plan.archive.manifest["preferences"], store, available
            )
            plan.replaced = changed + [
                name for name in plan.replaced if name.startswith("settings.")
            ]
            journal = replace(
                journal,
                replaced=tuple(plan.replaced),
                preferences_before=current.to_dict(),
                preferences_after=merged.to_dict(),
            )
            if changed:
                restore_journal.write_journal(store.root, journal)
                save_preferences(merged, replace_unparseable=malformed)
        if plan.config is not None:
            save_config(plan.config)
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
