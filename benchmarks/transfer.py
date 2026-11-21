"""Fetch one URL into a local file, checking its pinned digest, with bounded retries."""

from __future__ import annotations

import hashlib
import logging
import tempfile
import time
import urllib.request
from dataclasses import replace
from pathlib import Path

from benchmarks.models import ArchiveSpec, CorpusEntry

logger = logging.getLogger(__name__)

# Corpus archives come from third-party hosts whose throughput we do not
# control, and the cold benchmark-smoke job is dominated by that transfer
# (724 MB across six archives). The same unchanged code took 219 s of archive
# download on 2026-08-01, 436 s and 558 s on 2026-08-20, and had still not
# finished after 1191 s on 2026-09-17, when CI cancelled the job mid-write of
# cmu_clb.tar.bz2. urllib applies no socket timeout by default, so a host that
# accepts the connection and then stops sending hangs the job until the runner
# kills it. Bound each attempt on read stalls and retry: SourceForge picks a
# mirror per request, so a fresh request is a fresh mirror.
ARCHIVE_DOWNLOAD_ATTEMPTS = 3
ARCHIVE_RETRY_DELAY_SECONDS = 3.0
ARCHIVE_READ_TIMEOUT_SECONDS = 60.0
ARCHIVE_CHUNK_BYTES = 1024 * 1024


def hash_file(path: Path, algorithm: str) -> str:
    digest = hashlib.new(algorithm)
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_digest(spec: ArchiveSpec, path: Path) -> None:
    if not spec.expected_digest:
        return
    actual = hash_file(path, spec.digest_algorithm)
    if actual != spec.expected_digest:
        raise ValueError(
            f"Digest mismatch for {spec.key}: expected {spec.expected_digest}, got {actual}"
        )


def _attempt_download(
    spec: ArchiveSpec, destination: Path, *, max_bytes: int | None = None
) -> None:
    """Fetch one archive into ``destination``, verifying the pinned digest."""
    request = urllib.request.Request(spec.url, headers={"User-Agent": "vocal-analyzer-benchmarks"})
    with tempfile.NamedTemporaryFile(
        delete=False,
        dir=destination.parent,
        prefix=f"{destination.name}.",
        suffix=".tmp",
    ) as handle:
        temporary_path = Path(handle.name)

    try:
        started = time.monotonic()
        received = 0
        try:
            with (
                urllib.request.urlopen(request, timeout=ARCHIVE_READ_TIMEOUT_SECONDS) as response,
                temporary_path.open("wb") as output,
            ):
                while True:
                    chunk = response.read(ARCHIVE_CHUNK_BYTES)
                    if not chunk:
                        break
                    received += len(chunk)
                    if max_bytes is not None and received > max_bytes:
                        raise ValueError(f"Archive exceeds the {max_bytes}-byte download limit")
                    output.write(chunk)
        except Exception as exc:
            raise RuntimeError(
                f"Failed to download archive {spec.key} from {spec.url}: {exc}"
            ) from exc
        verify_digest(spec, temporary_path)
        temporary_path.replace(destination)
        elapsed = max(time.monotonic() - started, 1e-6)
        logger.info(
            "Downloaded %s: %.1f MB in %.0f s (%.2f MB/s)",
            spec.key,
            received / 1e6,
            elapsed,
            received / 1e6 / elapsed,
        )
    except Exception:
        temporary_path.unlink(missing_ok=True)
        raise


def download_with_retries(
    spec: ArchiveSpec, destination: Path, *, max_bytes: int | None = None
) -> None:
    last_error: Exception | None = None
    for attempt in range(1, ARCHIVE_DOWNLOAD_ATTEMPTS + 1):
        try:
            _attempt_download(spec, destination, max_bytes=max_bytes)
            return
        except (RuntimeError, ValueError) as exc:
            # RuntimeError covers transport faults (including the read-timeout
            # stall); ValueError is the pinned-digest mismatch a truncated body
            # produces. Both are transient properties of the mirror we drew.
            last_error = exc
            if attempt == ARCHIVE_DOWNLOAD_ATTEMPTS:
                break
            logger.warning(
                "Archive download attempt %d/%d for %s failed (%s); retrying",
                attempt,
                ARCHIVE_DOWNLOAD_ATTEMPTS,
                spec.key,
                exc,
            )
            time.sleep(ARCHIVE_RETRY_DELAY_SECONDS * attempt)
    assert last_error is not None
    raise last_error


def download_pinned_file(
    spec: ArchiveSpec, entry: CorpusEntry, destination: Path, *, force: bool = False
) -> None:
    """Fetch one entry's own file, whose URL and SHA256 its reference source pins."""
    if destination.exists() and not force:
        return
    reference = entry.reference_source or {}
    url = reference.get("url")
    sha256 = reference.get("sha256")
    if (
        reference.get("kind") != "pinned_http_file"
        or not isinstance(url, str)
        or not (isinstance(sha256, str) and sha256)
    ):
        raise ValueError(
            f"CorpusEntry '{entry.entry_id}' needs a pinned_http_file reference_source "
            "with url and sha256"
        )
    destination.parent.mkdir(parents=True, exist_ok=True)
    download_with_retries(
        replace(
            spec, key=entry.entry_id, url=url, expected_digest=sha256, digest_algorithm="sha256"
        ),
        destination,
    )
