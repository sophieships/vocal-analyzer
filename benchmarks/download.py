"""Download and extract benchmark corpus files."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import re
import shutil
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import UTC, datetime
from pathlib import Path

from benchmarks.models import ArchiveSpec, CorpusEntry, SuiteManifest
from benchmarks.paths import CORPUS_DIR, DOWNLOADS_DIR, ensure_layout
from benchmarks.suites import manifest_for_subset, subset_choices, suite_choices
from benchmarks.validation import klattwerk_anchors, ptdb_tug, synthetic_formants

logger = logging.getLogger(__name__)

# Per-file Mendeley transfers occasionally truncate mid-stream (the scheduled
# PVQD baseline saw pinned-hash mismatches on a different file each time);
# retry a few times with a short growing delay before failing the run.
MENDELEY_DOWNLOAD_ATTEMPTS = 3
MENDELEY_RETRY_DELAY_SECONDS = 2.0
MAX_HF_ROWS_STALLED_PAGE_REPEATS = 3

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
DIRECT_SOURCE_FORMATS = {
    "hf_rows",
    "mendeley_public_dataset",
    "ptdb_tug_http",
    "synthetic_formants",
    "klattwerk_anchors",
}


def _archive_suffix(spec: ArchiveSpec) -> str:
    return {
        "tar.bz2": ".tar.bz2",
        "tar.gz": ".tar.gz",
        "zip": ".zip",
        "hf_rows": ".json",
        "mendeley_public_dataset": ".json",
        "ptdb_tug_http": ".json",
        "synthetic_formants": ".json",
        "klattwerk_anchors": ".json",
    }[spec.format]


def archive_path(spec: ArchiveSpec) -> Path:
    return DOWNLOADS_DIR / f"{spec.key}{_archive_suffix(spec)}"


def _hash_file(path: Path, algorithm: str) -> str:
    digest = hashlib.new(algorithm)
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _verify_archive(spec: ArchiveSpec, path: Path) -> None:
    if not spec.expected_digest:
        return
    actual = _hash_file(path, spec.digest_algorithm)
    if actual != spec.expected_digest:
        raise ValueError(
            f"Digest mismatch for {spec.key}: expected {spec.expected_digest}, got {actual}"
        )


def _attempt_archive_download(spec: ArchiveSpec, destination: Path) -> None:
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
                    output.write(chunk)
                    received += len(chunk)
        except Exception as exc:
            raise RuntimeError(
                f"Failed to download archive {spec.key} from {spec.url}: {exc}"
            ) from exc
        _verify_archive(spec, temporary_path)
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


def download_archive(spec: ArchiveSpec, *, force: bool = False) -> Path:
    """Download one archive and verify its digest when pinned."""
    if spec.format in DIRECT_SOURCE_FORMATS:
        raise ValueError(f"{spec.format} sources do not materialize a local archive file")
    ensure_layout()
    destination = archive_path(spec)
    if destination.exists() and not force:
        _verify_archive(spec, destination)
        return destination

    last_error: Exception | None = None
    for attempt in range(1, ARCHIVE_DOWNLOAD_ATTEMPTS + 1):
        try:
            _attempt_archive_download(spec, destination)
            return destination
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


def _raw_entry_path(manifest: SuiteManifest, entry: CorpusEntry) -> Path:
    suffix = Path(entry.source_name).suffix
    return CORPUS_DIR / manifest.name / "raw" / entry.dataset / f"{entry.entry_id}{suffix}"


def _copy_zip_member(archive_file: Path, entry: CorpusEntry, destination: Path) -> None:
    _copy_zip_members(
        archive_file,
        SuiteManifest(
            name="_single_entry",
            version="local",
            archives={
                entry.archive_key: ArchiveSpec(
                    key=entry.archive_key,
                    url="file://local-only.zip",
                    format="zip",
                )
            },
            entries=(entry,),
        ),
        [entry],
        destinations={entry.entry_id: destination},
    )


def _copy_zip_members(
    archive_file: Path,
    manifest: SuiteManifest,
    entries: list[CorpusEntry],
    *,
    destinations: dict[str, Path] | None = None,
) -> dict[str, str]:
    remaining = {
        entry.entry_id: (
            entry,
            destinations.get(entry.entry_id, _raw_entry_path(manifest, entry))
            if destinations
            else _raw_entry_path(manifest, entry),
        )
        for entry in entries
    }
    resolved: dict[str, str] = {}
    with zipfile.ZipFile(archive_file) as archive:
        for member_name in archive.namelist():
            basename = Path(member_name).name
            matches = [
                entry_id
                for entry_id, (entry, _) in remaining.items()
                if _member_name_matches(basename, entry.source_name)
            ]
            for entry_id in matches:
                entry, destination = remaining.pop(entry_id)
                destination.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(member_name) as source, destination.open("wb") as target:
                    shutil.copyfileobj(source, target)
                resolved[entry.entry_id] = str(destination)
            if not remaining:
                break

    if remaining:
        missing = ", ".join(entry.source_name for entry, _ in remaining.values())
        raise FileNotFoundError(f"Could not find {missing} inside {archive_file.name}")
    return resolved


def _copy_tar_member(archive_file: Path, entry: CorpusEntry, destination: Path, mode: str) -> None:
    archive_format = "tar.gz" if mode == "r:gz" else "tar.bz2"
    _copy_tar_members(
        archive_file,
        SuiteManifest(
            name="_single_entry",
            version="local",
            archives={
                entry.archive_key: ArchiveSpec(
                    key=entry.archive_key,
                    url=f"file://local-only.{archive_format}",
                    format=archive_format,
                )
            },
            entries=(entry,),
        ),
        [entry],
        mode,
        destinations={entry.entry_id: destination},
    )


def _copy_tar_members(
    archive_file: Path,
    manifest: SuiteManifest,
    entries: list[CorpusEntry],
    mode: str,
    *,
    destinations: dict[str, Path] | None = None,
) -> dict[str, str]:
    remaining = {
        entry.entry_id: (
            entry,
            destinations.get(entry.entry_id, _raw_entry_path(manifest, entry))
            if destinations
            else _raw_entry_path(manifest, entry),
        )
        for entry in entries
    }
    resolved: dict[str, str] = {}
    with tarfile.open(archive_file, mode) as archive:
        for member in archive:
            if not member.isfile():
                continue
            basename = Path(member.name).name
            matches = [
                entry_id
                for entry_id, (entry, _) in remaining.items()
                if _member_name_matches(basename, entry.source_name)
            ]
            if not matches:
                continue

            for entry_id in matches:
                entry, destination = remaining.pop(entry_id)
                extracted = archive.extractfile(member)
                if extracted is None:
                    raise FileNotFoundError(
                        f"Could not extract {entry.source_name} from {archive_file.name}"
                    )
                destination.parent.mkdir(parents=True, exist_ok=True)
                with extracted, destination.open("wb") as target:
                    shutil.copyfileobj(extracted, target)
                resolved[entry.entry_id] = str(destination)
            if not remaining:
                break

    if remaining:
        missing = ", ".join(entry.source_name for entry, _ in remaining.values())
        raise FileNotFoundError(f"Could not find {missing} inside {archive_file.name}")
    return resolved


def _member_name_matches(actual_name: str, expected_name: str) -> bool:
    """Match archive members while tolerating known corpus naming quirks."""
    actual_base = Path(actual_name).name
    expected_base = Path(expected_name).name
    if actual_base == expected_base:
        return True
    if actual_base.lower() == expected_base.lower():
        return True

    actual_match = re.match(r"(?P<label>[A-Za-z]+)_[0-9-]+_(?P<index>[0-9]{4})\.wav$", actual_base)
    expected_match = re.match(
        r"(?P<label>[A-Za-z]+)_[0-9-]+_(?P<index>[0-9]{4})\.wav$",
        expected_base,
    )
    if actual_match and expected_match:
        return actual_match.group("label").lower() == expected_match.group(
            "label"
        ).lower() and actual_match.group("index") == expected_match.group("index")
    return False


def _fetch_json(url: str) -> object:
    request = urllib.request.Request(url, headers={"User-Agent": "vocal-analyzer-benchmarks"})
    try:
        with urllib.request.urlopen(request) as response:
            body = response.read()
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Failed to fetch JSON from {url}: {exc}") from exc
    try:
        return json.loads(body)
    except json.JSONDecodeError as exc:
        preview = body[:200].decode("utf-8", errors="replace")
        raise RuntimeError(f"Invalid JSON from {url} (preview: {preview!r}): {exc}") from exc


def _hf_rows_context(
    spec: ArchiveSpec,
    *,
    offset: int,
    row_idx: int | None = None,
) -> dict[str, str | int]:
    query = urllib.parse.parse_qs(urllib.parse.urlparse(spec.url).query)
    context: dict[str, str | int] = {
        "archive_key": spec.key,
        "dataset": query.get("dataset", ["<unknown>"])[0],
        "config": query.get("config", ["<unknown>"])[0],
        "split": query.get("split", ["<unknown>"])[0],
        "offset": offset,
    }
    if row_idx is not None:
        context["row_idx"] = row_idx
    return context


def _format_hf_rows_context(context: dict[str, str | int]) -> str:
    parts = [
        f"archive_key={context['archive_key']}",
        f"dataset={context['dataset']}",
        f"config={context['config']}",
        f"split={context['split']}",
        f"offset={context['offset']}",
    ]
    row_idx = context.get("row_idx")
    if row_idx is not None:
        parts.append(f"row_idx={row_idx}")
    return ", ".join(parts)


def _hf_rows_error(
    spec: ArchiveSpec,
    *,
    offset: int,
    row_idx: int | None,
    detail: str,
) -> ValueError:
    context = _format_hf_rows_context(_hf_rows_context(spec, offset=offset, row_idx=row_idx))
    return ValueError(f"Malformed Hugging Face rows payload ({context}): {detail}")


def _provenance_path(destination: Path) -> Path:
    return destination.with_suffix(f"{destination.suffix}.provenance.json")


def _write_json_atomic(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w",
        delete=False,
        dir=path.parent,
        prefix=f"{path.name}.",
        suffix=".tmp",
        encoding="utf-8",
    ) as handle:
        temporary_path = Path(handle.name)
        try:
            json.dump(payload, handle, indent=2, sort_keys=True)
            handle.write("\n")
        except Exception:
            temporary_path.unlink(missing_ok=True)
            raise
    try:
        temporary_path.replace(path)
    except OSError:
        temporary_path.unlink(missing_ok=True)
        raise


def _validated_hf_rows_payload(
    payload: object,
    spec: ArchiveSpec,
    *,
    offset: int,
) -> list[dict[str, object]]:
    if not isinstance(payload, dict):
        raise _hf_rows_error(
            spec,
            offset=offset,
            row_idx=None,
            detail=f"expected a JSON object, got {type(payload).__name__}",
        )
    rows = payload.get("rows")
    if not isinstance(rows, list):
        actual_type = type(rows).__name__ if rows is not None else "NoneType"
        raise _hf_rows_error(
            spec,
            offset=offset,
            row_idx=None,
            detail=f"expected top-level rows to be a list, got {actual_type}",
        )
    validated: list[dict[str, object]] = []
    for index, item in enumerate(rows):
        if not isinstance(item, dict):
            raise _hf_rows_error(
                spec,
                offset=offset,
                row_idx=index,
                detail=f"expected each rows item to be an object, got {type(item).__name__}",
            )
        validated.append(item)
    return validated


def _validated_hf_row(
    spec: ArchiveSpec,
    *,
    offset: int,
    item: dict[str, object],
    row_fallback_idx: int,
) -> tuple[int, dict[str, object], str, str]:
    raw_row_idx = item.get("row_idx")
    row_idx = raw_row_idx if isinstance(raw_row_idx, int) else row_fallback_idx
    row = item.get("row")
    if not isinstance(row, dict):
        raise _hf_rows_error(
            spec,
            offset=offset,
            row_idx=row_idx,
            detail=f"expected row to be an object, got {type(row).__name__}",
        )

    row_id = row.get("id")
    if not isinstance(row_id, str) or not row_id.strip():
        raise _hf_rows_error(
            spec,
            offset=offset,
            row_idx=row_idx,
            detail=(
                "row.id must be a non-empty string so we can match it to "
                f"manifest source_name values; got {row_id!r}"
            ),
        )

    audio = row.get("audio")
    if not isinstance(audio, list) or not audio:
        raise _hf_rows_error(
            spec,
            offset=offset,
            row_idx=row_idx,
            detail=(
                f"row.audio must be a non-empty list so we can fetch the clip bytes; got {audio!r}"
            ),
        )
    first_audio = audio[0]
    if not isinstance(first_audio, dict):
        raise _hf_rows_error(
            spec,
            offset=offset,
            row_idx=row_idx,
            detail=(
                "row.audio[0] must be an object containing src/type fields; "
                f"got {type(first_audio).__name__}"
            ),
        )
    audio_src = first_audio.get("src")
    if not isinstance(audio_src, str) or not audio_src.strip():
        raise _hf_rows_error(
            spec,
            offset=offset,
            row_idx=row_idx,
            detail=(f"row.audio[0].src must be a non-empty string download URL; got {audio_src!r}"),
        )
    parsed_audio_src = urllib.parse.urlparse(audio_src)
    if parsed_audio_src.scheme not in {"http", "https"}:
        raise _hf_rows_error(
            spec,
            offset=offset,
            row_idx=row_idx,
            detail=(
                "row.audio[0].src must use http or https so benchmark downloads stay "
                f"network-only and auditable; got {audio_src!r}"
            ),
        )
    return row_idx, row, row_id, audio_src


def _download_hf_audio_with_provenance(
    spec: ArchiveSpec,
    destination: Path,
    *,
    offset: int,
    row_idx: int,
    row_id: str,
    audio_src: str,
    source_name: str,
) -> None:
    request = urllib.request.Request(
        audio_src,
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

    response_url = audio_src
    headers: dict[str, object] = {}
    context = _hf_rows_context(spec, offset=offset, row_idx=row_idx)
    try:
        try:
            with urllib.request.urlopen(request) as response, temporary_path.open("wb") as target:
                shutil.copyfileobj(response, target)
                response_url = response.geturl() if hasattr(response, "geturl") else audio_src
                headers = {
                    "content_type": response.headers.get("Content-Type"),
                    "content_length": response.headers.get("Content-Length"),
                    "etag": response.headers.get("ETag"),
                    "last_modified": response.headers.get("Last-Modified"),
                }
        except Exception as exc:
            raise RuntimeError(
                f"Failed to download Hugging Face audio "
                f"({_format_hf_rows_context(context)}, row_id={row_id}) "
                f"from {audio_src}: {exc}"
            ) from exc

        temporary_path.replace(destination)
        provenance_path = _provenance_path(destination)
        try:
            _write_json_atomic(
                provenance_path,
                {
                    "source_type": "huggingface_rows",
                    "archive_key": spec.key,
                    "rows_endpoint": spec.url,
                    "dataset": context["dataset"],
                    "config": context["config"],
                    "split": context["split"],
                    "offset": offset,
                    "row_idx": row_idx,
                    "row_id": row_id,
                    "source_name": source_name,
                    "local_filename": destination.name,
                    "downloaded_at": datetime.now(UTC).isoformat(),
                    "audio": {
                        "requested_url": audio_src,
                        "response_url": response_url,
                        **headers,
                        "sha256": _hash_file(destination, "sha256"),
                        "size_bytes": destination.stat().st_size,
                    },
                },
            )
        except OSError as exc:
            logger.warning(
                "Failed to write Hugging Face provenance sidecar %s: %s",
                provenance_path,
                exc,
            )
    except Exception:
        temporary_path.unlink(missing_ok=True)
        raise


def _copy_hf_rows_entries(
    spec: ArchiveSpec,
    manifest: SuiteManifest,
    entries: list[CorpusEntry],
    *,
    batch_size: int = 100,
) -> dict[str, str]:
    remaining = {entry.entry_id: (entry, _raw_entry_path(manifest, entry)) for entry in entries}
    resolved: dict[str, str] = {}
    offset = 0
    previous_page_marker: tuple[tuple[int, str], ...] | None = None
    seen_page_markers: set[tuple[tuple[int, str], ...]] = set()
    stalled_page_repeats = 0
    while remaining:
        remaining_before_page = len(remaining)
        payload = _fetch_json(f"{spec.url}&offset={offset}&length={batch_size}")
        rows = _validated_hf_rows_payload(payload, spec, offset=offset)
        if not rows:
            break
        current_page_marker: list[tuple[int, str]] = []
        for row_fallback_idx, item in enumerate(rows):
            row_idx, _row, row_id, audio_src = _validated_hf_row(
                spec,
                offset=offset,
                item=item,
                row_fallback_idx=row_fallback_idx,
            )
            current_page_marker.append((row_idx, row_id))
            matches = [
                entry_id
                for entry_id, (entry, _) in remaining.items()
                if _member_name_matches(f"{row_id}.wav", entry.source_name)
            ]
            if not matches:
                continue

            for entry_id in matches:
                entry, destination = remaining.pop(entry_id)
                _download_hf_audio_with_provenance(
                    spec,
                    destination,
                    offset=offset,
                    row_idx=row_idx,
                    row_id=row_id,
                    audio_src=audio_src,
                    source_name=entry.source_name,
                )
                resolved[entry.entry_id] = str(destination)
        page_marker = tuple(current_page_marker)
        if page_marker == previous_page_marker:
            raise RuntimeError(
                "Aborting Hugging Face rows pagination for "
                f"{spec.key} at offset {offset}: received repeated page marker "
                f"{page_marker} twice in a row"
            )
        if len(remaining) < remaining_before_page or page_marker not in seen_page_markers:
            stalled_page_repeats = 0
        else:
            stalled_page_repeats += 1
            if stalled_page_repeats >= MAX_HF_ROWS_STALLED_PAGE_REPEATS:
                raise RuntimeError(
                    "Aborting Hugging Face rows pagination for "
                    f"{spec.key} at offset {offset}: page markers repeated without "
                    f"meaningful progress {stalled_page_repeats} times; "
                    f"last page marker was {page_marker}"
                )
        seen_page_markers.add(page_marker)
        previous_page_marker = page_marker
        offset += len(rows)

    if remaining:
        missing = ", ".join(entry.source_name for entry, _ in remaining.values())
        raise FileNotFoundError(f"Could not find {missing} via rows endpoint {spec.key}")
    return resolved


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
        actual_sha = _hash_file(temporary_path, "sha256")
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
                        "sha256": _hash_file(destination, "sha256"),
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


def materialize_entry(manifest: SuiteManifest, entry: CorpusEntry, *, force: bool = False) -> Path:
    """Download the source archive and extract the requested raw file."""
    raw_path = _raw_entry_path(manifest, entry)
    spec = manifest.archive(entry.archive_key)
    if spec.format == "klattwerk_anchors":
        klattwerk_anchors.materialize_entry(spec, entry, raw_path, force=force)
        return raw_path
    if spec.format == "ptdb_tug_http" and ptdb_tug.is_entry_materialized(raw_path) and not force:
        return raw_path
    if (
        spec.format == "synthetic_formants"
        and synthetic_formants.is_entry_materialized(raw_path)
        and not force
    ):
        return raw_path
    if (
        spec.format not in {"ptdb_tug_http", "synthetic_formants"}
        and raw_path.exists()
        and not force
    ):
        return raw_path

    if spec.format == "hf_rows":
        _copy_hf_rows_entries(spec, manifest, [entry])
    elif spec.format == "mendeley_public_dataset":
        _copy_mendeley_entries(spec, manifest, [entry])
    elif spec.format == "ptdb_tug_http":
        ptdb_tug.materialize_entry(spec, entry, raw_path, force=force)
    elif spec.format == "synthetic_formants":
        synthetic_formants.materialize_entry(spec, entry, raw_path, force=force)
    elif spec.format == "zip":
        archive_file = download_archive(spec, force=force)
        _copy_zip_member(archive_file, entry, raw_path)
    elif spec.format == "tar.gz":
        archive_file = download_archive(spec, force=force)
        _copy_tar_member(archive_file, entry, raw_path, "r:gz")
    elif spec.format == "tar.bz2":
        archive_file = download_archive(spec, force=force)
        _copy_tar_member(archive_file, entry, raw_path, "r:bz2")
    else:
        raise ValueError(f"Unsupported archive format: {spec.format}")
    return raw_path


def materialize_manifest(manifest: SuiteManifest, *, force: bool = False) -> dict[str, str]:
    """Ensure every manifest entry exists locally and return a path map."""
    resolved: dict[str, str] = {}
    entries_by_archive: dict[str, list[CorpusEntry]] = {}
    for entry in manifest.entries:
        entries_by_archive.setdefault(entry.archive_key, []).append(entry)

    for archive_key, archive_entries in entries_by_archive.items():
        if manifest.archive(archive_key).format == "klattwerk_anchors":
            for entry in archive_entries:
                resolved[entry.entry_id] = str(materialize_entry(manifest, entry, force=force))
            continue
        pending: list[CorpusEntry] = []
        for entry in archive_entries:
            raw_path = _raw_entry_path(manifest, entry)
            spec = manifest.archive(entry.archive_key)
            if (
                spec.format == "ptdb_tug_http"
                and ptdb_tug.is_entry_materialized(raw_path)
                and not force
            ):
                resolved[entry.entry_id] = str(raw_path)
                continue
            if (
                spec.format == "synthetic_formants"
                and synthetic_formants.is_entry_materialized(raw_path)
                and not force
            ):
                resolved[entry.entry_id] = str(raw_path)
                continue
            if (
                spec.format not in {"ptdb_tug_http", "synthetic_formants"}
                and raw_path.exists()
                and not force
            ):
                resolved[entry.entry_id] = str(raw_path)
                continue
            pending.append(entry)

        if not pending:
            continue

        spec = manifest.archive(archive_key)
        if spec.format == "hf_rows":
            resolved.update(_copy_hf_rows_entries(spec, manifest, pending))
            continue
        if spec.format == "mendeley_public_dataset":
            resolved.update(_copy_mendeley_entries(spec, manifest, pending))
            continue
        if spec.format == "ptdb_tug_http":
            for entry in pending:
                raw_path = _raw_entry_path(manifest, entry)
                ptdb_tug.materialize_entry(spec, entry, raw_path, force=force)
                resolved[entry.entry_id] = str(raw_path)
            continue
        if spec.format == "synthetic_formants":
            for entry in pending:
                raw_path = _raw_entry_path(manifest, entry)
                synthetic_formants.materialize_entry(spec, entry, raw_path, force=force)
                resolved[entry.entry_id] = str(raw_path)
            continue
        retry_with_redownload = not force
        download_force = force
        while True:
            archive_file = download_archive(spec, force=download_force)
            try:
                if spec.format == "zip":
                    resolved.update(_copy_zip_members(archive_file, manifest, pending))
                elif spec.format == "tar.gz":
                    resolved.update(_copy_tar_members(archive_file, manifest, pending, "r:gz"))
                elif spec.format == "tar.bz2":
                    resolved.update(_copy_tar_members(archive_file, manifest, pending, "r:bz2"))
                else:
                    raise ValueError(f"Unsupported archive format: {spec.format}")
                break
            except (EOFError, tarfile.TarError, zipfile.BadZipFile) as exc:
                if not retry_with_redownload:
                    raise
                logger.warning(
                    "Archive recovery retry for %s at %s after extract failure: %s",
                    spec.key,
                    archive_file,
                    exc,
                )
                archive_file.unlink(missing_ok=True)
                download_force = True
                retry_with_redownload = False
    return resolved


def digest_report(manifest: SuiteManifest) -> list[dict[str, str]]:
    """Return computed archive digests for the downloaded archives."""
    rows: list[dict[str, str]] = []
    for spec in manifest.archives.values():
        if spec.format in DIRECT_SOURCE_FORMATS:
            continue
        path = archive_path(spec)
        if not path.exists():
            continue
        rows.append(
            {
                "archive_key": spec.key,
                "path": str(path),
                "algorithm": spec.digest_algorithm,
                "digest": _hash_file(path, spec.digest_algorithm),
            }
        )
    return rows


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--suite",
        choices=suite_choices(),
        default="public-seed",
        help="Benchmark suite to materialize.",
    )
    parser.add_argument(
        "--subset",
        choices=subset_choices(),
        default="all",
        help="Optional suite subset to materialize.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-download archives and re-extract raw corpus files.",
    )
    parser.add_argument(
        "--digests",
        action="store_true",
        help="Print a JSON digest report for downloaded archives instead of extracting files.",
    )
    return parser.parse_args()


def main() -> None:
    try:
        args = _parse_args()
        manifest = manifest_for_subset(args.suite, args.subset)
        if args.digests:
            print(json.dumps(digest_report(manifest), indent=2))
            return

        resolved = materialize_manifest(manifest, force=args.force)
        print(json.dumps({"suite": args.suite, "subset": args.subset, "files": resolved}, indent=2))
    except (FileNotFoundError, FileExistsError, RuntimeError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
