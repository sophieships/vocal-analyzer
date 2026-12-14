"""Recover the SVD speaker groups from pinned metadata without reading recordings."""

from __future__ import annotations

import csv
import hashlib
import io
import zipfile
from collections import defaultdict
from collections.abc import Iterable, Mapping
from pathlib import Path

from benchmarks.range_reader import RangeReader
from benchmarks.validation import svd

OVERVIEW_SHA256 = "1f53ea50e3217d318294940158eba09090ecb0ae560c4d705d4a7144c968aee4"
DIRECTORY_SHA256 = "6b1db6a46a8b435b32c8bf22283063fd55368a333421b16002f9f99b418aca60"
REPLAY_SHA256 = "f440efaa6bb80a87737beb4b008ac892dd3bfd61ae64b084c23cb2fe24fd42ef"
ASSIGNMENT_SHA256 = "eff24126df2b8c3351da11990c9141663a35c6a7d54070b16efb33c67a1a84c2"


def digest(rows: Iterable[str]) -> str:
    return hashlib.sha256("\n".join(sorted(rows)).encode()).hexdigest()


def contrast_sessions() -> tuple[list[str], list[str]]:
    """The pilot used the first 60 lexicographically sorted sessions."""
    sessions = sorted(row["session"] for row in svd.read_sessions())
    if digest(sessions) != REPLAY_SHA256:
        raise ValueError("Reaudit the speaker groups before changing the contrast replay")
    return sessions[:60], sessions[60:]


def partitions(people: Mapping[str, str], exposed: set[str]) -> dict[str, str]:
    """Map source sessions to splits. Every channel, edit and order uses its source session."""
    result = {}
    for session, speaker in people.items():
        if not speaker.strip():
            raise ValueError("Missing SVD speaker identity")
        if speaker in exposed:
            continue
        key = f"vocal-analyzer-group-v1/svd/{speaker}".encode()
        bucket = int.from_bytes(hashlib.sha256(key).digest()[:8], "big") % 100
        result[session] = "development" if bucket < 70 else "validation" if bucket < 85 else "final"
    return result


def _verified(path: Path, expected: str) -> bytes:
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"Unexpected digest for {path.name}")
    return data


def audit(overview: Path, directory: Path) -> dict[str, object]:
    rows = list(
        csv.DictReader(_verified(overview, OVERVIEW_SHA256).decode("utf-8-sig").splitlines())
    )
    people = {r["AufnahmeID"]: r["SprecherID"] for r in rows}
    if len(people) != len(rows) or not all(people.values()):
        raise ValueError("Incomplete or ambiguous SVD session identities")
    # ZIP64 offsets refer to the entire archive. Only the central directory is needed.
    url = f"https://zenodo.org/api/records/{svd.ZENODO_RECORD}/files/data.zip/content"
    index = RangeReader(url, 17_881_176_281, tail=_verified(directory, DIRECTORY_SHA256))
    with io.BufferedReader(index) as stream, zipfile.ZipFile(stream) as archive:
        entries = archive.infolist()
    members = {info.filename.removeprefix("data/"): info for info in entries}
    if len(members) != len(entries):
        raise ValueError("Duplicate SVD archive paths")
    pilot, replay = contrast_sessions()
    used = {people[s] for s in pilot + replay}
    if len(used) != len(pilot) + len(replay):
        raise ValueError("Repeated speaker in the historical SVD replay")

    # The first phrase in data.zip was inspected during archive discovery.
    probe = next(name for name in members if name.endswith("-phrase.nsp"))
    excluded = used | {people[probe.split("/")[0]]}
    assignments = partitions(people, excluded)
    eligible = svd.select_sessions(rows, members, per_cell=len(rows))
    split = {
        r["session"]: assignments[r["session"]] for r in eligible if r["session"] in assignments
    }
    fingerprint = digest(f"{people[s]}\t{s}\t{part}" for s, part in split.items())
    if fingerprint != ASSIGNMENT_SHA256:
        raise ValueError("SVD allocation changed")

    # Screen for duplicates across owners, including recordings with no catalog entry.
    owners: dict[tuple[int, int], set[str | None]] = defaultdict(set)
    for name, entry in members.items():
        if name.endswith(".nsp"):
            owners[entry.CRC, entry.file_size].add(people.get(name.split("/")[0]))
    groups = {}
    for part in ("development", "validation", "final"):
        sessions = [s for s, group in split.items() if group == part]
        names = [svd.member_names(s, task)[0] for s in sessions for task in svd.TASKS]
        signatures = []
        for name in names:
            info = members[name]
            if len(owners[info.CRC, info.file_size]) != 1:
                raise ValueError("An SVD speech member may have multiple owners")
            signatures.append(f"{name}\t{info.CRC:08x}\t{info.file_size}")
        groups[part] = {
            "speakers": len({people[s] for s in sessions}),
            "speech_members": len(names),
            "speech_manifest_sha256": digest(signatures),
        }
    egg = {r["session"] for r in svd.read_sessions() if svd.session_tasks(r)}
    return {
        "historical_speakers": len(used),
        "historical_egg_overlap": [len(egg.intersection(group)) for group in (pilot, replay)],
        "outside_replay": len({people[r["session"]] for r in eligible} - used),
        "pilot_sessions_sha256": digest(pilot),
        "replay_sessions_sha256": digest(replay),
        "assignment_sha256": fingerprint,
        "partitions": groups,
    }
