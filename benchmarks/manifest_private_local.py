"""Private benchmark suite helpers.

Local-only manifests and baselines live under ``benchmarks/private_local/`` and
stay out of git. The public harness can import this module safely even when no
private data has been configured yet.
"""

from __future__ import annotations

import json
from pathlib import Path

from benchmarks.models import ArchiveSpec, CorpusEntry, SuiteManifest
from benchmarks.paths import PRIVATE_LOCAL_DIR


def manifest_path() -> Path:
    """Return the expected location of the local-only manifest file."""
    return PRIVATE_LOCAL_DIR / "manifest.json"


def load_manifest(path: Path | None = None) -> SuiteManifest:
    """Load the local-only private benchmark manifest from disk."""
    manifest_file = path or manifest_path()
    if not manifest_file.exists():
        raise FileNotFoundError(
            "Private-local benchmark suite is not configured. "
            f"Create {manifest_file} with SuiteManifest-compatible JSON first."
        )

    payload = json.loads(manifest_file.read_text())
    if not isinstance(payload, dict):
        raise ValueError(f"Private-local manifest {manifest_file} must contain a JSON object.")

    archives_payload = payload.get("archives")
    entries_payload = payload.get("entries")
    if not isinstance(archives_payload, dict):
        raise ValueError(
            f"Private-local manifest {manifest_file} must define an 'archives' object."
        )
    if not isinstance(entries_payload, list):
        raise ValueError(
            f"Private-local manifest {manifest_file} must define an 'entries' list."
        )

    archives = {
        key: ArchiveSpec(**value)
        for key, value in archives_payload.items()
        if isinstance(value, dict)
    }
    if len(archives) != len(archives_payload):
        raise ValueError(
            f"Private-local manifest {manifest_file} contains a non-object archive spec."
        )

    entries: list[CorpusEntry] = []
    protocol = payload.get("protocol")
    if protocol is not None and protocol != "v1":
        raise ValueError(
            f"Private-local manifest {manifest_file} uses unsupported protocol {protocol!r}."
        )
    for item in entries_payload:
        if not isinstance(item, dict):
            raise ValueError(
                f"Private-local manifest {manifest_file} contains a non-object corpus entry."
            )
        if protocol == "v1":
            missing = [
                field
                for field in ("stage", "speaker_profile_id", "recording_conditions")
                if item.get(field) in (None, "")
            ]
            if missing:
                missing_text = ", ".join(missing)
                raise ValueError(
                    f"Private-local protocol v1 entry {item.get('entry_id', '<unknown>')!r} "
                    f"is missing required field(s): {missing_text}"
                )
        entries.append(CorpusEntry(**item))

    name = payload.get("name") or "private-local"
    version = payload.get("version") or "v1"
    if not isinstance(name, str) or not isinstance(version, str):
        raise ValueError(
            f"Private-local manifest {manifest_file} must define string 'name' and 'version'."
        )

    return SuiteManifest(
        name=name,
        version=version,
        archives=archives,
        entries=tuple(entries),
    )
