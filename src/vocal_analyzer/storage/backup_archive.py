"""The backup file (``.vab``), written by the installed app in the browser version's format.

The browser version reads and writes it in ``web/app/storage/interchange.ts``; its layout and
limits are in ``web/app/storage/README.md`` ("Backup format"). This module writes the same
bytes, so a backup from either build restores into the other: the eight bytes ``VABAK001``, a
big-endian uint32 length, the UTF-8 JSON envelope ``{"body": <manifest text>, "sha256": <hex
of body>}``, then each artifact's bytes in manifest order. The manifest's rows are built by
the caller; this module adds ``format``, ``version`` and the artifact list.
"""

from __future__ import annotations

import hashlib
import json
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any, Final

MAGIC: Final = b"VABAK001"
FORMAT: Final = "vocal-analyzer-backup"
VERSION: Final = 3
ARCHIVE_BYTES: Final = 2 * 1024**3
MANIFEST_BYTES: Final = 16 * 1024**2
ARTIFACT_BYTES: Final = 128 * 1024**2
MAX_ITEMS: Final = 10_000
STAGING_PREFIX: Final = "vocal-analyzer-backup-"
_CHUNK: Final = 1024 * 1024


class ArchiveError(ValueError):
    """A backup that cannot be written or read; ``code`` names the reason for the API."""

    def __init__(self, message: str, *, code: str = "archive_invalid") -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ArtifactSource:
    """A file to carry as an artifact: its manifest id, where it is and its media type."""

    id: str
    path: Path
    media_type: str


def _digest(path: Path) -> tuple[str, int]:
    sha = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            sha.update(chunk)
            size += len(chunk)
    return sha.hexdigest(), size


def write_archive(
    rows: dict[str, Any], artifacts: Sequence[ArtifactSource], out: IO[bytes]
) -> None:
    """Write a version-3 backup of ``rows`` (every manifest key except format, version and
    artifacts) and ``artifacts`` to ``out``."""
    entries: list[dict[str, Any]] = []
    for artifact in artifacts:
        digest, size = _digest(artifact.path)
        if size > ARTIFACT_BYTES:
            raise ArchiveError("A recording is larger than the 128 MiB a backup can hold.")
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
        with artifact.path.open("rb") as handle:
            while chunk := handle.read(_CHUNK):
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
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        prefix=STAGING_PREFIX, suffix=".vab", dir=directory, delete=False
    ) as handle:
        path = Path(handle.name)
        try:
            write_archive(rows, artifacts, handle)
        except BaseException:
            handle.close()
            path.unlink(missing_ok=True)
            raise
    return path


def discard_staged_archive(path: Path) -> None:
    """Remove a file ``write_staged_archive`` returned."""
    path.unlink(missing_ok=True)
