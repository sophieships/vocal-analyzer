"""Download and extract benchmark corpus files."""

from __future__ import annotations

import argparse
import json
import logging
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

from benchmarks.archive_members import (
    _copy_tar_member,
    _copy_tar_members,
    _copy_zip_member,
    _copy_zip_members,
    _member_name_matches,
    _raw_entry_path,
)
from benchmarks.download_io import _fetch_json, _hash_file, _provenance_path, _write_json_atomic
from benchmarks.mendeley_source import _copy_mendeley_entries
from benchmarks.models import ArchiveSpec, CorpusEntry, SuiteManifest
from benchmarks.paths import DOWNLOADS_DIR, ensure_layout
from benchmarks.suites import manifest_for_subset, subset_choices, suite_choices
from benchmarks.validation import klattwerk_anchors, ptdb_tug, synthetic_formants

logger = logging.getLogger(__name__)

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
