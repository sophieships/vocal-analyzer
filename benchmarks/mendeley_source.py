"""Download files from a public Mendeley Data dataset with a provenance sidecar."""

from __future__ import annotations

import logging
import shutil
import tempfile
import time
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

from benchmarks.archive_members import _raw_entry_path
from benchmarks.download_io import _fetch_json, _provenance_path, _write_json_atomic
from benchmarks.models import ArchiveSpec, CorpusEntry, SuiteManifest
from benchmarks.transfer import hash_file

logger = logging.getLogger(__name__)

# Per-file Mendeley transfers occasionally truncate mid-stream (the scheduled
# PVQD baseline saw pinned-hash mismatches on a different file each time);
# retry a few times with a short growing delay before failing the run.
MENDELEY_DOWNLOAD_ATTEMPTS = 3
MENDELEY_RETRY_DELAY_SECONDS = 2.0


def _validated_mendeley_files_payload(
    payload: object,
    spec: ArchiveSpec,
) -> list[dict[str, object]]:
    if not isinstance(payload, dict):
        raise ValueError(
            f"Malformed Mendeley dataset payload for {spec.key}: expected a JSON object, "
            f"got {type(payload).__name__}"
        )
    files = payload.get("files")
    if not isinstance(files, list):
        actual_type = type(files).__name__ if files is not None else "NoneType"
        raise ValueError(
            f"Malformed Mendeley dataset payload for {spec.key}: expected files to be "
            f"a list, got {actual_type}"
        )
    validated: list[dict[str, object]] = []
    for index, item in enumerate(files):
        if not isinstance(item, dict):
            raise ValueError(
                f"Malformed Mendeley dataset payload for {spec.key}: files[{index}] "
                f"must be an object, got {type(item).__name__}"
            )
        validated.append(item)
    return validated


def _mendeley_file_details(file_payload: dict[str, object]) -> dict[str, object]:
    details = file_payload.get("content_details")
    if not isinstance(details, dict):
        return {}
    return details


def _mendeley_entry_reference(entry: CorpusEntry) -> dict[str, object]:
    reference = entry.reference_source or {}
    if reference.get("kind") != "mendeley_public_file":
        raise ValueError(
            f"CorpusEntry '{entry.entry_id}' must include a mendeley_public_file "
            "reference_source for Mendeley materialization."
        )
    return reference


def _mendeley_download_url(
    *,
    spec: ArchiveSpec,
    entry: CorpusEntry,
    file_payload: dict[str, object],
) -> str:
    details = _mendeley_file_details(file_payload)
    download_url = details.get("download_url")
    if not isinstance(download_url, str) or not download_url.strip():
        raise ValueError(
            f"Mendeley file metadata for {entry.source_name!r} in {spec.key} "
            "does not include content_details.download_url."
        )
    parsed = urllib.parse.urlparse(download_url)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError(
            f"Mendeley file metadata for {entry.source_name!r} in {spec.key} "
            f"uses unsupported download URL {download_url!r}."
        )
    return download_url


def _validate_mendeley_file_identity(
    *,
    spec: ArchiveSpec,
    entry: CorpusEntry,
    file_payload: dict[str, object],
) -> None:
    reference = _mendeley_entry_reference(entry)
    actual_id = file_payload.get("id")
    expected_id = reference.get("file_id")
    if expected_id is not None and actual_id != expected_id:
        raise ValueError(
            f"Mendeley file id mismatch for {entry.entry_id}: expected {expected_id}, "
            f"got {actual_id}"
        )

    details = _mendeley_file_details(file_payload)
    actual_sha = details.get("sha256_hash")
    expected_sha = reference.get("sha256")
    if expected_sha is not None and actual_sha != expected_sha:
        raise ValueError(
            f"Mendeley SHA256 mismatch in metadata for {entry.entry_id}: expected "
            f"{expected_sha}, got {actual_sha}"
        )

    actual_size = details.get("size", file_payload.get("size"))
    expected_size = reference.get("size_bytes")
    if expected_size is not None and actual_size != expected_size:
        raise ValueError(
            f"Mendeley size mismatch in metadata for {entry.entry_id}: expected "
            f"{expected_size}, got {actual_size}"
        )

    if file_payload.get("status") not in {None, "COMPLETED"}:
        raise ValueError(
            f"Mendeley file {entry.source_name!r} in {spec.key} is not completed: "
            f"{file_payload.get('status')}"
        )


def _download_mendeley_file_with_provenance(
    *,
    spec: ArchiveSpec,
    entry: CorpusEntry,
    file_payload: dict[str, object],
    destination: Path,
) -> None:
    # Mendeley serves files via a redirect to S3, and urllib treats a dropped
    # connection as end-of-stream — a truncated body surfaces here as a SHA256
    # or size mismatch against the pinned reference, not as a network error.
    # Both failure shapes are transient (the metadata identity was already
    # validated against the pin before download), so retry the transfer before
    # giving up.
    last_error: Exception | None = None
    for attempt in range(1, MENDELEY_DOWNLOAD_ATTEMPTS + 1):
        try:
            _attempt_mendeley_download(
                spec=spec,
                entry=entry,
                file_payload=file_payload,
                destination=destination,
            )
            return
        except (RuntimeError, ValueError) as exc:
            last_error = exc
            if attempt == MENDELEY_DOWNLOAD_ATTEMPTS:
                break
            logger.warning(
                "Mendeley download attempt %d/%d for %s failed (%s); retrying",
                attempt,
                MENDELEY_DOWNLOAD_ATTEMPTS,
                entry.entry_id,
                exc,
            )
            time.sleep(MENDELEY_RETRY_DELAY_SECONDS * attempt)
    assert last_error is not None
    raise last_error


def _attempt_mendeley_download(
    *,
    spec: ArchiveSpec,
    entry: CorpusEntry,
    file_payload: dict[str, object],
    destination: Path,
) -> None:
    reference = _mendeley_entry_reference(entry)
    download_url = _mendeley_download_url(spec=spec, entry=entry, file_payload=file_payload)
    request = urllib.request.Request(
        download_url,
        headers={"User-Agent": "vocal-analyzer-benchmarks"},
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        delete=False,
        dir=destination.parent,
        prefix=f"{destination.name}.",
        suffix=".tmp",
    ) as handle:
        temporary_path = Path(handle.name)

    response_url = download_url
    headers: dict[str, object] = {}
    try:
        try:
            with urllib.request.urlopen(request) as response, temporary_path.open("wb") as target:
                shutil.copyfileobj(response, target)
                response_url = response.geturl() if hasattr(response, "geturl") else download_url
                headers = {
                    "content_type": response.headers.get("Content-Type"),
                    "content_length": response.headers.get("Content-Length"),
                    "etag": response.headers.get("ETag"),
                    "last_modified": response.headers.get("Last-Modified"),
                }
        except Exception as exc:
            raise RuntimeError(
                f"Failed to download Mendeley file {entry.source_name!r} "
                f"for {entry.entry_id} from {download_url}: {exc}"
            ) from exc

        expected_sha = reference.get("sha256")
        actual_sha = hash_file(temporary_path, "sha256")
        if isinstance(expected_sha, str) and actual_sha != expected_sha:
            raise ValueError(
                f"Mendeley SHA256 mismatch for downloaded {entry.entry_id}: expected "
                f"{expected_sha}, got {actual_sha}"
            )
        expected_size = reference.get("size_bytes")
        if isinstance(expected_size, int) and temporary_path.stat().st_size != expected_size:
            raise ValueError(
                f"Mendeley size mismatch for downloaded {entry.entry_id}: expected "
                f"{expected_size}, got {temporary_path.stat().st_size}"
            )

        temporary_path.replace(destination)
        provenance_path = _provenance_path(destination)
        try:
            _write_json_atomic(
                provenance_path,
                {
                    "source_type": "mendeley_public_dataset",
                    "archive_key": spec.key,
                    "dataset_api_url": spec.url,
                    "dataset_doi": reference.get("dataset_doi"),
                    "dataset_version": reference.get("dataset_version"),
                    "source_name": entry.source_name,
                    "local_filename": destination.name,
                    "downloaded_at": datetime.now(UTC).isoformat(),
                    "file": {
                        "id": file_payload.get("id"),
                        "requested_url": download_url,
                        "response_url": response_url,
                        **headers,
                        "sha256": hash_file(destination, "sha256"),
                        "size_bytes": destination.stat().st_size,
                    },
                },
            )
        except OSError as exc:
            logger.warning(
                "Failed to write Mendeley provenance sidecar %s: %s",
                provenance_path,
                exc,
            )
    except Exception:
        temporary_path.unlink(missing_ok=True)
        raise


def _copy_mendeley_entries(
    spec: ArchiveSpec,
    manifest: SuiteManifest,
    entries: list[CorpusEntry],
) -> dict[str, str]:
    files = _validated_mendeley_files_payload(_fetch_json(spec.url), spec)
    by_filename = {
        file_payload.get("filename"): file_payload
        for file_payload in files
        if isinstance(file_payload.get("filename"), str)
    }
    resolved: dict[str, str] = {}
    missing: list[str] = []
    for entry in entries:
        file_payload = by_filename.get(entry.source_name)
        if file_payload is None:
            missing.append(entry.source_name)
            continue
        _validate_mendeley_file_identity(
            spec=spec,
            entry=entry,
            file_payload=file_payload,
        )
        destination = _raw_entry_path(manifest, entry)
        _download_mendeley_file_with_provenance(
            spec=spec,
            entry=entry,
            file_payload=file_payload,
            destination=destination,
        )
        resolved[entry.entry_id] = str(destination)

    if missing:
        raise FileNotFoundError(
            f"Could not find {', '.join(missing)} via Mendeley dataset endpoint {spec.key}"
        )
    return resolved
