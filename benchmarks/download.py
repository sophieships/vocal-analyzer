"""Download and extract benchmark corpus files."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import tarfile
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from benchmarks.manifest_public import PUBLIC_SEED_MANIFEST
from benchmarks.models import ArchiveSpec, CorpusEntry, SuiteManifest
from benchmarks.paths import CORPUS_DIR, DOWNLOADS_DIR, ensure_layout


def _archive_suffix(spec: ArchiveSpec) -> str:
    return {
        "tar.bz2": ".tar.bz2",
        "tar.gz": ".tar.gz",
        "zip": ".zip",
        "hf_rows": ".json",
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


def download_archive(spec: ArchiveSpec, *, force: bool = False) -> Path:
    """Download one archive and verify its digest when pinned."""
    if spec.format == "hf_rows":
        raise ValueError("rows-backed sources do not materialize a local archive file")
    ensure_layout()
    destination = archive_path(spec)
    if destination.exists() and not force:
        _verify_archive(spec, destination)
        return destination

    request = urllib.request.Request(spec.url, headers={"User-Agent": "vocal-analyzer-benchmarks"})
    with tempfile.NamedTemporaryFile(
        delete=False,
        dir=destination.parent,
        prefix=f"{destination.name}.",
        suffix=".tmp",
    ) as handle:
        temporary_path = Path(handle.name)

    try:
        with urllib.request.urlopen(request) as response, temporary_path.open("wb") as output:
            shutil.copyfileobj(response, output)
        _verify_archive(spec, temporary_path)
        temporary_path.replace(destination)
    except Exception:
        temporary_path.unlink(missing_ok=True)
        raise
    return destination


def _raw_entry_path(manifest: SuiteManifest, entry: CorpusEntry) -> Path:
    suffix = Path(entry.source_name).suffix
    return CORPUS_DIR / manifest.name / "raw" / entry.dataset / f"{entry.entry_id}{suffix}"


def _copy_zip_member(archive_file: Path, entry: CorpusEntry, destination: Path) -> None:
    with zipfile.ZipFile(archive_file) as archive:
        for member_name in archive.namelist():
            if not _member_name_matches(Path(member_name).name, entry.source_name):
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(member_name) as source, destination.open("wb") as target:
                shutil.copyfileobj(source, target)
            return
    raise FileNotFoundError(f"Could not find {entry.source_name} inside {archive_file.name}")


def _copy_zip_members(
    archive_file: Path,
    manifest: SuiteManifest,
    entries: list[CorpusEntry],
) -> dict[str, str]:
    remaining = {
        entry.entry_id: (entry, _raw_entry_path(manifest, entry))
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
    with tarfile.open(archive_file, mode) as archive:
        for member in archive.getmembers():
            if not member.isfile() or not _member_name_matches(
                Path(member.name).name,
                entry.source_name,
            ):
                continue
            extracted = archive.extractfile(member)
            if extracted is None:
                break
            destination.parent.mkdir(parents=True, exist_ok=True)
            with extracted, destination.open("wb") as target:
                shutil.copyfileobj(extracted, target)
            return
    raise FileNotFoundError(f"Could not find {entry.source_name} inside {archive_file.name}")


def _copy_tar_members(
    archive_file: Path,
    manifest: SuiteManifest,
    entries: list[CorpusEntry],
    mode: str,
) -> dict[str, str]:
    remaining = {
        entry.entry_id: (entry, _raw_entry_path(manifest, entry))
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


def _fetch_json(url: str) -> dict[str, object]:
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
        raise RuntimeError(
            f"Invalid JSON from {url} (preview: {preview!r}): {exc}"
        ) from exc


def _copy_hf_rows_entries(
    spec: ArchiveSpec,
    manifest: SuiteManifest,
    entries: list[CorpusEntry],
    *,
    batch_size: int = 100,
) -> dict[str, str]:
    remaining = {
        entry.entry_id: (entry, _raw_entry_path(manifest, entry))
        for entry in entries
    }
    resolved: dict[str, str] = {}
    offset = 0
    while remaining:
        payload = _fetch_json(f"{spec.url}&offset={offset}&length={batch_size}")
        rows = payload.get("rows", [])
        if not rows:
            break
        for item in rows:
            row = item.get("row", {})
            row_id = row.get("id")
            if not isinstance(row_id, str):
                continue
            matches = [
                entry_id
                for entry_id, (entry, _) in remaining.items()
                if _member_name_matches(f"{row_id}.wav", entry.source_name)
            ]
            if not matches:
                continue

            audio = row.get("audio", [])
            if not audio:
                continue
            audio_src = audio[0].get("src")
            if not isinstance(audio_src, str):
                continue

            request = urllib.request.Request(
                audio_src,
                headers={"User-Agent": "vocal-analyzer-benchmarks"},
            )
            for entry_id in matches:
                entry, destination = remaining.pop(entry_id)
                destination.parent.mkdir(parents=True, exist_ok=True)
                with urllib.request.urlopen(request) as response, destination.open("wb") as target:
                    shutil.copyfileobj(response, target)
                resolved[entry.entry_id] = str(destination)
        offset += len(rows)

    if remaining:
        missing = ", ".join(entry.source_name for entry, _ in remaining.values())
        raise FileNotFoundError(f"Could not find {missing} via rows endpoint {spec.key}")
    return resolved


def materialize_entry(manifest: SuiteManifest, entry: CorpusEntry, *, force: bool = False) -> Path:
    """Download the source archive and extract the requested raw file."""
    raw_path = _raw_entry_path(manifest, entry)
    if raw_path.exists() and not force:
        return raw_path

    spec = manifest.archive(entry.archive_key)
    if spec.format == "hf_rows":
        _copy_hf_rows_entries(spec, manifest, [entry])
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
        pending: list[CorpusEntry] = []
        for entry in archive_entries:
            raw_path = _raw_entry_path(manifest, entry)
            if raw_path.exists() and not force:
                resolved[entry.entry_id] = str(raw_path)
                continue
            pending.append(entry)

        if not pending:
            continue

        spec = manifest.archive(archive_key)
        if spec.format == "hf_rows":
            resolved.update(_copy_hf_rows_entries(spec, manifest, pending))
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
            except (EOFError, tarfile.TarError, zipfile.BadZipFile):
                if not retry_with_redownload:
                    raise
                archive_file.unlink(missing_ok=True)
                download_force = True
                retry_with_redownload = False
    return resolved


def digest_report(manifest: SuiteManifest) -> list[dict[str, str]]:
    """Return computed archive digests for the downloaded archives."""
    rows: list[dict[str, str]] = []
    for spec in manifest.archives.values():
        if spec.format == "hf_rows":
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
    args = _parse_args()
    if args.digests:
        print(json.dumps(digest_report(PUBLIC_SEED_MANIFEST), indent=2))
        return

    resolved = materialize_manifest(PUBLIC_SEED_MANIFEST, force=args.force)
    print(json.dumps({"suite": PUBLIC_SEED_MANIFEST.name, "files": resolved}, indent=2))


if __name__ == "__main__":
    main()
