"""Copy selected members out of downloaded corpus ZIP and TAR archives."""

from __future__ import annotations

import re
import shutil
import tarfile
import zipfile
from pathlib import Path

from benchmarks.models import ArchiveSpec, CorpusEntry, SuiteManifest
from benchmarks.validation import vocadito
from vocal_analyzer.benchmark_reader.paths import CORPUS_DIR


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
                sidecar = (entry.reference_source or {}).get("archive_sidecar")
                if isinstance(sidecar, str):
                    _copy_zip_sidecar(archive, member_name, sidecar, destination)
                with archive.open(member_name) as source, destination.open("wb") as target:
                    shutil.copyfileobj(source, target)
                resolved[entry.entry_id] = str(destination)
            if not remaining:
                break

    if remaining:
        missing = ", ".join(entry.source_name for entry, _ in remaining.values())
        raise FileNotFoundError(f"Could not find {missing} inside {archive_file.name}")
    return resolved


def _copy_zip_sidecar(
    archive: zipfile.ZipFile, audio_member: str, sidecar: str, destination: Path
) -> None:
    """Extract an entry's reference file, written before its audio marks the entry present."""
    candidates = [
        name
        for name in archive.namelist()
        if Path(name).name == sidecar and not name.startswith("__MACOSX/")
    ]
    if len(candidates) != 1:
        raise FileNotFoundError(
            f"Expected one {sidecar} for {audio_member} inside the archive, found {len(candidates)}"
        )
    with archive.open(candidates[0]) as source:
        vocadito.reference_sidecar_path(destination).write_bytes(source.read())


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
