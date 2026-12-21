"""The backup file (``.vab``), written by the installed app in the browser version's format.

The browser version reads it in ``web/app/storage/archive-format.ts`` and writes it in
``web/app/storage/interchange.ts``; its layout and limits are in ``web/app/storage/BACKUP.md``
("Backup format"). This module writes the same bytes, so a backup from either build restores
into the other: the eight bytes ``VABAK001``, a big-endian uint32 length, the UTF-8 JSON
envelope ``{"body": <manifest text>, "sha256": <hex of body>}``, then each artifact's bytes in
manifest order. The manifest's rows are built by
the caller; this module adds ``format``, ``version`` and the artifact list. The reader checks
the same structure the browser's reader does before the caller looks at a row, and refuses a
version newer than this build writes with ``archive_version_unsupported``.

From version 4 a session row's report is an artifact of its own (``resultId``, media type
``RESULT_MEDIA_TYPE``) instead of ``session.result``, so the manifest stays under its 16 MiB
limit however many sessions a backup holds; a session saved without an analysis has
``resultId`` null. The reader puts each report back into its row, so
callers see every version's sessions in the version-3 shape.
"""

from __future__ import annotations

import hashlib
import json
import re
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import IO, Any, Final, cast

MAGIC: Final = b"VABAK001"
FORMAT: Final = "vocal-analyzer-backup"
VERSION: Final = 4
RESULT_MEDIA_TYPE: Final = "application/json"
ARCHIVE_BYTES: Final = 2 * 1024**3
MANIFEST_BYTES: Final = 16 * 1024**2
ARTIFACT_BYTES: Final = 128 * 1024**2
MAX_ITEMS: Final = 10_000
STAGING_PREFIX: Final = "vocal-analyzer-backup-"
_CHUNK: Final = 1024 * 1024
_ARTIFACT_ID: Final = re.compile(r"[a-zA-Z0-9_-]{1,160}")
_SHA256: Final = re.compile(r"[a-f0-9]{64}")


class ArchiveError(ValueError):
    """A backup that cannot be written or read; ``code`` names the reason for the API."""

    def __init__(self, message: str, *, code: str = "archive_invalid") -> None:
        super().__init__(message)
        self.code = code


def rerun_request_time(row: dict[str, Any]) -> str | None:
    """Read a UTC request instant without confusing the installed take date for one."""
    if "requested_at" in row:
        value = row["requested_at"]
    else:
        runtime = row["provenance"].get("runtime")
        if not isinstance(runtime, dict) or runtime.get("id") == "installed":
            return None
        # Earlier browser exports already kept the request time on the job.
        value = row["job"]["created_at"]
    if isinstance(value, str) and re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:[.][0-9]{1,6})?(?:Z|[+]00:00)",
        value,
    ):
        try:
            return datetime.fromisoformat(value).isoformat()
        except ValueError as exc:
            raise ArchiveError("Invalid rerun request date.") from exc
    raise ArchiveError("Invalid rerun request date.")


@dataclass(frozen=True)
class ArtifactSource:
    """An artifact to carry: its manifest id, its bytes (a file, or bytes in memory) and its
    media type."""

    id: str
    source: Path | bytes
    media_type: str

    def chunks(self) -> Iterator[bytes]:
        if isinstance(self.source, bytes):
            yield self.source
            return
        with self.source.open("rb") as handle:
            while chunk := handle.read(_CHUNK):
                yield chunk


def _digest(artifact: ArtifactSource) -> tuple[str, int]:
    sha = hashlib.sha256()
    size = 0
    for chunk in artifact.chunks():
        sha.update(chunk)
        size += len(chunk)
    return sha.hexdigest(), size


def write_archive(
    rows: dict[str, Any], artifacts: Sequence[ArtifactSource], out: IO[bytes]
) -> None:
    """Write a version-4 backup of ``rows`` (every manifest key except format, version and
    artifacts) and ``artifacts`` to ``out``."""
    entries: list[dict[str, Any]] = []
    for artifact in artifacts:
        digest, size = _digest(artifact)
        if size > ARTIFACT_BYTES:
            what = "report" if artifact.media_type == RESULT_MEDIA_TYPE else "recording"
            raise ArchiveError(f"A {what} is larger than the 128 MiB a backup can hold.")
        entries.append(
            {
                "id": artifact.id,
                "byteLength": size,
                "mediaType": artifact.media_type,
                "sha256": digest,
            }
        )
    body = json.dumps(
        {"format": FORMAT, "version": VERSION, **rows, "artifacts": entries},
        allow_nan=False,
        separators=(",", ":"),
    ).encode()
    envelope = json.dumps(
        {"body": body.decode(), "sha256": hashlib.sha256(body).hexdigest()},
        separators=(",", ":"),
    ).encode()
    if len(envelope) > MANIFEST_BYTES:
        raise ArchiveError("The backup's metadata is larger than 16 MiB.")
    if (
        len(MAGIC) + 4 + len(envelope) + sum(entry["byteLength"] for entry in entries)
        > ARCHIVE_BYTES
    ):
        raise ArchiveError("The backup would be larger than 2 GiB.")
    out.write(MAGIC + len(envelope).to_bytes(4, "big") + envelope)
    for artifact, entry in zip(artifacts, entries, strict=True):
        written = 0
        for chunk in artifact.chunks():
            out.write(chunk)
            written += len(chunk)
        if written != entry["byteLength"]:
            raise ArchiveError("A recording changed while the backup was written. Export again.")


def staging_directory(data_root: Path) -> Path:
    """The folder under the data root where backup files are written before they are sent."""
    return data_root / "backup-staging"


def sweep_staging(directory: Path) -> None:
    """Remove backup files an interrupted export left in ``directory`` (that folder only, and
    only names starting with ``STAGING_PREFIX``)."""
    for path in directory.glob(STAGING_PREFIX + "*.vab"):
        path.unlink(missing_ok=True)


def write_staged_archive(
    rows: dict[str, Any], artifacts: Sequence[ArtifactSource], directory: Path
) -> Path:
    """Write the backup to a new file in ``directory`` and return its path. The caller removes
    it with ``discard_staged_archive`` once it is sent; ``sweep_staging`` removes one a crash
    left behind."""
    path = new_staged_file(directory)
    try:
        with path.open("wb") as handle:
            write_archive(rows, artifacts, handle)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return path


def new_staged_file(directory: Path) -> Path:
    """Create an empty backup file in ``directory``, for an export or an uploaded backup;
    ``sweep_staging`` and ``discard_staged_archive`` remove it."""
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        prefix=STAGING_PREFIX, suffix=".vab", dir=directory, delete=False
    ) as handle:
        return Path(handle.name)


def discard_staged_archive(path: Path) -> None:
    """Remove a file ``write_staged_archive`` returned."""
    path.unlink(missing_ok=True)


@dataclass(frozen=True)
class ArtifactSpan:
    """Where one artifact's bytes sit in a backup file."""

    offset: int
    length: int
    media_type: str
    sha256: str


@dataclass(frozen=True)
class Archive:
    """A backup file whose envelope, checksums and artifact list were checked."""

    path: Path
    manifest: dict[str, Any]
    artifacts: Mapping[str, ArtifactSpan]


def _reject_constant(name: str) -> None:
    raise ArchiveError("Backup metadata must contain finite JSON values.")


def _manifest(path: Path, size: int) -> tuple[dict[str, Any], int]:
    if size > ARCHIVE_BYTES or size < len(MAGIC) + 4:
        raise ArchiveError("Backup size is invalid or exceeds the 2 GiB limit.")
    with path.open("rb") as handle:
        header = handle.read(len(MAGIC) + 4)
        if header[: len(MAGIC)] != MAGIC:
            raise ArchiveError("Unsupported backup. Choose a Vocal Analyzer backup (.vab).")
        length = int.from_bytes(header[len(MAGIC) :], "big")
        if length < 1 or length > MANIFEST_BYTES or len(header) + length > size:
            raise ArchiveError("Backup manifest length is invalid.")
        raw = handle.read(length)
    try:
        envelope = json.loads(raw)
        body = envelope["body"]
        expected = envelope["sha256"]
    except (ValueError, TypeError, KeyError) as exc:
        raise ArchiveError("Backup manifest is not valid JSON.") from exc
    if (
        not isinstance(body, str)
        or not isinstance(expected, str)
        or hashlib.sha256(body.encode()).hexdigest() != expected
    ):
        raise ArchiveError("Backup manifest checksum failed. Use an intact backup.")
    try:
        manifest = json.loads(body, parse_constant=_reject_constant)
    except ValueError as exc:
        raise ArchiveError("Backup contents are not valid JSON.") from exc
    if not isinstance(manifest, dict) or manifest.get("format") != FORMAT:
        raise ArchiveError("Unsupported backup. Choose a Vocal Analyzer backup (.vab).")
    version = manifest.get("version")
    if isinstance(version, int) and not isinstance(version, bool) and version > VERSION:
        raise ArchiveError(
            f"This backup was made by a newer version of Vocal Analyzer (backup format "
            f"{version}; this version reads formats 1 to {VERSION}). Update the app and restore "
            "it again. Nothing was changed.",
            code="archive_version_unsupported",
        )
    if version not in (1, 2, 3, 4):
        raise ArchiveError("Backup version is unsupported.")
    return manifest, len(header) + length


def read_archive(path: Path) -> Archive:
    """Check the backup at ``path`` the way the browser's reader does and return its contents.

    Every artifact's length and SHA-256 are verified, and every one must be referenced by a
    session or job row. A version-4 session's report is read from its artifact into
    ``session.result``, and ``artifacts`` then holds the recordings only. The rows themselves
    are the caller's to validate.
    """
    size = path.stat().st_size
    manifest, offset = _manifest(path, size)
    manifest.setdefault("jobs", [])
    sessions: Any = manifest.get("sessions")
    jobs: Any = manifest["jobs"]
    entries: Any = manifest.get("artifacts")
    settings: Any = manifest.get("settings")
    if (
        not all(isinstance(value, list) for value in (sessions, jobs, entries, settings))
        or len(sessions) + len(jobs) > MAX_ITEMS
        or len(entries) > MAX_ITEMS
        or len(settings) > MAX_ITEMS
    ):
        raise ArchiveError("Backup collection limits exceeded.")
    if not isinstance(manifest.get("preferences"), dict):
        raise ArchiveError("Backup preferences are invalid.")
    spans: dict[str, ArtifactSpan] = {}
    with path.open("rb") as handle:
        handle.seek(offset)
        for entry in entries:
            if (
                not isinstance(entry, dict)
                or not isinstance(entry.get("id"), str)
                or not _ARTIFACT_ID.fullmatch(entry["id"])
                or entry["id"] in spans
                or not isinstance(entry.get("byteLength"), int)
                or isinstance(entry["byteLength"], bool)
                or not 0 <= entry["byteLength"] <= ARTIFACT_BYTES
                or not isinstance(entry.get("mediaType"), str)
                or len(entry["mediaType"]) > 200
                or not isinstance(entry.get("sha256"), str)
                or not _SHA256.fullmatch(entry["sha256"])
                or offset + entry["byteLength"] > size
            ):
                raise ArchiveError("Backup has invalid, duplicate, or truncated artifacts.")
            sha = hashlib.sha256()
            remaining = entry["byteLength"]
            while remaining:
                chunk = handle.read(min(_CHUNK, remaining))
                sha.update(chunk)
                remaining -= len(chunk)
            if sha.hexdigest() != entry["sha256"]:
                raise ArchiveError(
                    f"Recording checksum failed: {entry['id']}. Use an intact backup."
                )
            spans[entry["id"]] = ArtifactSpan(
                offset, entry["byteLength"], entry["mediaType"], entry["sha256"]
            )
            offset += entry["byteLength"]
    if offset != size:
        raise ArchiveError("Backup contains trailing data.")
    # Span ids are strings, so an id of any other type fails the comparison below.
    used = cast(
        set[str],
        {row.get("audioId") for row in (*sessions, *jobs) if isinstance(row, dict)} - {None},
    )
    results = _read_results(path, sessions, spans) if manifest["version"] >= 4 else set()
    if used | results != set(spans) or used & results:
        raise ArchiveError("Backup recording references are incomplete or unreferenced.")
    return Archive(path, manifest, {key: spans[key] for key in used})


def _read_results(path: Path, sessions: list[Any], spans: Mapping[str, ArtifactSpan]) -> set[str]:
    """Move each version-4 session's report from its artifact into ``session.result`` and
    return the ids of those artifacts."""
    read: set[str] = set()
    with path.open("rb") as handle:
        for row in sessions:
            session = row.get("session") if isinstance(row, dict) else None
            if not isinstance(session, dict) or "resultId" not in row:
                raise ArchiveError("A session in the backup has no report.")
            if "result" in session:
                raise ArchiveError("A session in the backup has two reports.")
            result_id = row.pop("resultId")
            # A session saved without an analysis names no report.
            if result_id is None:
                session["result"] = None
                continue
            if (
                not isinstance(result_id, str)
                or (span := spans.get(result_id)) is None
                or span.media_type != RESULT_MEDIA_TYPE
            ):
                raise ArchiveError("A session in the backup has no report.")
            handle.seek(span.offset)
            try:
                session["result"] = json.loads(
                    handle.read(span.length), parse_constant=_reject_constant
                )
            except ValueError as exc:
                raise ArchiveError("A session's report in the backup is not valid JSON.") from exc
            read.add(result_id)
    return read


def copy_artifact(archive: Archive, artifact_id: str, destination: Path) -> None:
    """Write one artifact's bytes to ``destination``, which must not exist yet."""
    span = archive.artifacts[artifact_id]
    with archive.path.open("rb") as source, destination.open("xb") as out:
        source.seek(span.offset)
        remaining = span.length
        while remaining:
            chunk = source.read(min(_CHUNK, remaining))
            out.write(chunk)
            remaining -= len(chunk)
