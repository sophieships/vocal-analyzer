"""Download and extract benchmark corpus files."""

from __future__ import annotations

import argparse
import json
import logging
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

from benchmarks.archive_members import (
    _copy_tar_member,
    _copy_tar_members,
    _copy_zip_member,
    _copy_zip_members,
    _raw_entry_path,
)
from benchmarks.download_io import _hash_file
from benchmarks.hf_rows_source import _copy_hf_rows_entries
from benchmarks.mendeley_source import _copy_mendeley_entries
from benchmarks.models import ArchiveSpec, CorpusEntry, SuiteManifest
from benchmarks.paths import DOWNLOADS_DIR, ensure_layout
from benchmarks.suites import manifest_for_subset, subset_choices, suite_choices
from benchmarks.validation import klattwerk_anchors, ptdb_tug, synthetic_formants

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
