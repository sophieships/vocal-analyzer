"""Download and extract benchmark corpus files."""

from __future__ import annotations

import argparse
import json
import logging
import tarfile
import zipfile
from pathlib import Path

from benchmarks.archive_members import (
    _copy_tar_member,
    _copy_tar_members,
    _copy_zip_member,
    _copy_zip_members,
    _raw_entry_path,
)
from benchmarks.hf_rows_source import _copy_hf_rows_entries
from benchmarks.mendeley_source import _copy_mendeley_entries
from benchmarks.models import ArchiveSpec, CorpusEntry, SuiteManifest
from benchmarks.paths import DOWNLOADS_DIR, ensure_layout
from benchmarks.suites import (
    get_suite_manifest,
    manifest_for_subset,
    subset_choices,
    suite_choices,
)
from benchmarks.transfer import (
    download_pinned_file,
    download_with_retries,
    hash_file,
    verify_digest,
)
from benchmarks.validation import (
    klattwerk_anchors,
    munson_dolquist,
    ptdb_tug,
    svd,
    synthetic_formants,
    world_resynth,
)

logger = logging.getLogger(__name__)

DIRECT_SOURCE_FORMATS = {
    "pinned_http_files",
    "hf_rows",
    "mendeley_public_dataset",
    "ptdb_tug_http",
    "svd_zenodo_zip",
    "synthetic_formants",
    "klattwerk_anchors",
    "world_resynth",
}


# Formats whose entries each come from their own source rather than one archive.
PER_ENTRY_MATERIALIZERS = {
    "pinned_http_files": download_pinned_file,
    "ptdb_tug_http": ptdb_tug.materialize_entry,
    "synthetic_formants": synthetic_formants.materialize_entry,
}


def _archive_suffix(spec: ArchiveSpec) -> str:
    return {
        "tar.bz2": ".tar.bz2",
        "tar.gz": ".tar.gz",
        "zip": ".zip",
        "hf_rows": ".json",
        "mendeley_public_dataset": ".json",
        "pinned_http_files": ".json",
        "ptdb_tug_http": ".json",
        "svd_zenodo_zip": ".json",
        "synthetic_formants": ".json",
        "klattwerk_anchors": ".json",
        "world_resynth": ".json",
    }[spec.format]


def archive_path(spec: ArchiveSpec) -> Path:
    return DOWNLOADS_DIR / f"{spec.key}{_archive_suffix(spec)}"


def download_archive(spec: ArchiveSpec, *, force: bool = False) -> Path:
    """Download one archive and verify its digest when pinned."""
    if spec.format in DIRECT_SOURCE_FORMATS:
        raise ValueError(f"{spec.format} sources do not materialize a local archive file")
    ensure_layout()
    destination = archive_path(spec)
    if destination.exists() and not force:
        verify_digest(spec, destination)
        return destination
    download_with_retries(spec, destination)
    return destination


def materialize_entry(manifest: SuiteManifest, entry: CorpusEntry, *, force: bool = False) -> Path:
    """Download the source archive and extract the requested raw file."""
    raw_path = _raw_entry_path(manifest, entry)
    spec = manifest.archive(entry.archive_key)
    if spec.format == "klattwerk_anchors":
        klattwerk_anchors.materialize_entry(spec, entry, raw_path, force=force)
        return raw_path
    if spec.format == "world_resynth":
        if force or not world_resynth.is_entry_materialized(raw_path):
            world_resynth.materialize_entry(
                spec, entry, raw_path, source_path=_world_source_path(entry), force=force
            )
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
    elif spec.format in PER_ENTRY_MATERIALIZERS:
        PER_ENTRY_MATERIALIZERS[spec.format](spec, entry, raw_path, force=force)
    elif spec.format == "svd_zenodo_zip":
        svd.materialize_entries(spec, [(entry, raw_path)], archive_path(spec))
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


def _world_source_path(entry: CorpusEntry) -> Path:
    """Materialize the existing suite recording a WORLD row resynthesizes."""
    reference = entry.reference_source or {}
    source_suite = reference.get("source_suite")
    source_entry_id = reference.get("source_entry_id")
    if not isinstance(source_suite, str) or not isinstance(source_entry_id, str):
        raise ValueError(f"WORLD row {entry.entry_id} does not name its source recording")
    source_manifest = get_suite_manifest(source_suite)
    source_entry = next((e for e in source_manifest.entries if e.entry_id == source_entry_id), None)
    if source_entry is None:
        raise FileNotFoundError(f"{source_suite} has no entry {source_entry_id!r}")
    return materialize_entry(source_manifest, source_entry)


def materialize_manifest(manifest: SuiteManifest, *, force: bool = False) -> dict[str, str]:
    """Ensure every manifest entry exists locally and return a path map."""
    resolved: dict[str, str] = {}
    entries_by_archive: dict[str, list[CorpusEntry]] = {}
    for entry in manifest.entries:
        entries_by_archive.setdefault(entry.archive_key, []).append(entry)

    for archive_key, archive_entries in entries_by_archive.items():
        if manifest.archive(archive_key).format in {"klattwerk_anchors", "world_resynth"}:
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
        if spec.key == munson_dolquist.OSF_ARCHIVE_KEY:
            targets = [(entry, _raw_entry_path(manifest, entry)) for entry in pending]
            munson_dolquist.materialize_wavs_from_zip(targets, force=force)
            resolved.update({entry.entry_id: str(path) for entry, path in targets})
            continue
        if spec.format in PER_ENTRY_MATERIALIZERS:
            for entry in pending:
                raw_path = _raw_entry_path(manifest, entry)
                PER_ENTRY_MATERIALIZERS[spec.format](spec, entry, raw_path, force=force)
                resolved[entry.entry_id] = str(raw_path)
            continue
        if spec.format == "svd_zenodo_zip":
            targets = [(entry, _raw_entry_path(manifest, entry)) for entry in pending]
            svd.materialize_entries(spec, targets, archive_path(spec))
            resolved.update({entry.entry_id: str(path) for entry, path in targets})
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
                "digest": hash_file(path, spec.digest_algorithm),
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
