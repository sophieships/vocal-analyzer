"""Saarbrücken Voice Database (SVD) adapter: paired speech and EGG from Zenodo.

The Zenodo record ships each condition as one ZIP; ``healthy.zip`` (6.0 GB) holds
the normal-labelled sessions. Selected members are read with HTTP range requests
against the ZIP's central directory, so only the chosen ``.nsp`` speech files and
their ``-egg.egg`` partners reach the cache. Both are Kay CSL ``FORMDS16`` files at
50 kHz, read by ``csl``; the EGG reference is derived at that rate before the speech is
resampled.

The committed session list carries session id, sex, age band and the tasks the
analyzer can score; birth dates, recording dates and every health field stay out. The
selected members' names, CRC-32 and sizes are pinned by one SHA-256 and listed in a
cache manifest at download time.
``svd_reference`` derives the EGG reference track when a row is normalized.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import http.client
import io
import json
import math
import time
import urllib.error
import urllib.request
import zipfile
from collections import Counter
from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import numpy as np

from benchmarks.download_io import _write_json_atomic
from benchmarks.models import ArchiveSpec, CorpusEntry
from benchmarks.validation import csl, egg_f0
from benchmarks.validation.ptdb_tug import _write_bytes_atomic
from vocal_analyzer.engine.audio import MIN_DURATION_SECONDS

ZENODO_RECORD = "16874898"
DATASET_DOI = "10.5281/zenodo.16874898"
LICENSE = "CC-BY-4.0"
HEALTHY_ZIP_URL = f"https://zenodo.org/api/records/{ZENODO_RECORD}/files/healthy.zip/content"
HEALTHY_ZIP_MD5 = "67789ec89a161ce26d562719bc8d1aaa"
HEALTHY_ZIP_SIZE = 6_020_018_616
OVERVIEW_MEMBER = "overview.csv"
SESSIONS_PATH = Path(__file__).with_name("svd_sessions_v2.csv")
# SHA-256 over the sorted "name<TAB>crc32 as 8 hex digits<TAB>size<LF>" rows of every
# speech and EGG member the committed sessions select, read from the central directory.
MEMBERS_SHA256 = "195a52989d45c5db9801206878f76e7eccfd480f442d8c4efafbcebc4d64ac6e"
MEMBER_MANIFEST_SCHEMA = "svd-egg-members-v1"
REFERENCE_KIND = "svd_egg_f0_track"
TASKS: Mapping[str, str] = {
    "i_h": "high",
    "a_h": "high",
    "u_h": "high",
    "i_lhl": "glide",
    "a_lhl": "glide",
    "u_lhl": "glide",
}
SEXES: Mapping[str, str] = {"w": "female", "m": "male"}
AGE_BANDS: tuple[tuple[str, int, int], ...] = (
    ("under-18", 0, 17),
    ("18-29", 18, 29),
    ("30-44", 30, 44),
    ("45-59", 45, 59),
    ("60-plus", 60, 200),
)
SESSIONS_PER_CELL = 50
SESSION_FIELDS = ("session", "sex", "age_band", "tasks")
REFERENCE_TIME_STEP_S = 0.01
# Enough of a member's start to hold the CSL header chunks before SDA_.
CSL_HEAD_BYTES = 4096
RANGE_BUFFER_BYTES = 512 * 1024
HTTP_TIMEOUT_S = 60
# Zenodo drops an occasional range response mid-body (IncompleteRead after a few
# hundred sessions in the first full fetch); a fresh request for the same range
# succeeds, so each range read gets a few attempts with a growing pause.
RANGE_ATTEMPTS = 4
RANGE_RETRY_DELAY_S = 2.0


class RangeReader(io.RawIOBase):
    """A seekable read-only file over an HTTP resource that serves byte ranges."""

    def __init__(self, url: str, size: int) -> None:
        self.url = url
        self.size = size
        self.position = 0

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.position

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        base = {io.SEEK_SET: 0, io.SEEK_CUR: self.position, io.SEEK_END: self.size}[whence]
        self.position = base + offset
        return self.position

    def readinto(self, buffer: bytearray | memoryview) -> int:  # type: ignore[override]
        if self.position >= self.size or len(buffer) == 0:
            return 0
        end = min(self.size, self.position + len(buffer)) - 1
        request = urllib.request.Request(
            self.url,
            headers={
                "Range": f"bytes={self.position}-{end}",
                "User-Agent": "vocal-analyzer-benchmarks",
            },
        )
        payload = self._fetch(request)
        buffer[: len(payload)] = payload
        self.position += len(payload)
        return len(payload)

    def _fetch(self, request: urllib.request.Request) -> bytes:
        for attempt in range(1, RANGE_ATTEMPTS + 1):
            try:
                with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT_S) as response:
                    if response.status != 206:
                        raise RuntimeError(
                            f"{self.url} ignored the range request (HTTP {response.status})"
                        )
                    return bytes(response.read())
            except (http.client.IncompleteRead, urllib.error.URLError, TimeoutError):
                if attempt == RANGE_ATTEMPTS:
                    raise
                time.sleep(RANGE_RETRY_DELAY_S * attempt)
        raise AssertionError("unreachable")


def open_remote_zip(url: str = HEALTHY_ZIP_URL, size: int = HEALTHY_ZIP_SIZE) -> zipfile.ZipFile:
    """Open the remote ZIP; only the central directory is fetched until a member is read."""
    return zipfile.ZipFile(io.BufferedReader(RangeReader(url, size), RANGE_BUFFER_BYTES))


def reference_times(sample_count: int, sample_rate: float) -> np.ndarray:
    """Return the 10 ms grid from one step in to the last whole step before the end."""
    steps = math.floor(sample_count / sample_rate / REFERENCE_TIME_STEP_S + 1e-9)
    return np.arange(1, steps) * REFERENCE_TIME_STEP_S


def egg_reference(payload: bytes) -> tuple[egg_f0.EggReference, int]:
    """Derive the EGG reference track from a CSL EGG file; also return its sample rate."""
    samples, rate = csl.read_csl(payload)
    reference = egg_f0.egg_reference(
        samples.astype(float) / 32768.0, rate, reference_times(samples.size, rate)
    )
    return reference, rate


def is_scorable(speech_head: bytes, speech_size: int, egg: bytes) -> bool:
    """Return whether the analyzer can score a row against its EGG reference.

    The analyzer refuses speech shorter than ``MIN_DURATION_SECONDS``, and a reference
    whose every frame is ambiguous (NaN) leaves no frame to score.
    """
    if csl.duration_s(speech_head, speech_size) < MIN_DURATION_SECONDS:
        return False
    reference, _rate = egg_reference(egg)
    return not bool(np.isnan(reference.f0_hz).all())


def member_names(session: str, task: str) -> tuple[str, str]:
    """Return the speech and EGG member paths for one session and task."""
    stem = f"{session}/vowels/{session}-{task}"
    return f"{stem}.nsp", f"{stem}-egg.egg"


def age_band(recorded: str, born: str) -> str:
    """Return the age band for completed years at recording."""
    recorded_on = date.fromisoformat(recorded)
    born_on = date.fromisoformat(born)
    age = (
        recorded_on.year
        - born_on.year
        - ((recorded_on.month, recorded_on.day) < (born_on.month, born_on.day))
    )
    for name, low, high in AGE_BANDS:
        if low <= age <= high:
            return name
    raise ValueError(f"Age {age} falls outside every band")


def audit_pairs(names: Iterable[str]) -> dict[str, int]:
    """Count speech files, EGG files, and files whose partner is missing."""
    names = set(names)
    speech = {n for n in names if n.endswith(".nsp")}
    egg = {n for n in names if n.endswith("-egg.egg")}
    return {
        "speech_files": len(speech),
        "egg_files": len(egg),
        "speech_without_egg": sum(
            1 for n in speech if n.removesuffix(".nsp") + "-egg.egg" not in egg
        ),
        "egg_without_speech": sum(
            1 for n in egg if n.removesuffix("-egg.egg") + ".nsp" not in speech
        ),
    }


def _shuffle_key(session: str) -> str:
    return hashlib.sha256(f"svd-egg-v1:{session}".encode()).hexdigest()


def select_sessions(
    overview: Iterable[Mapping[str, str]],
    members: Mapping[str, zipfile.ZipInfo],
    per_cell: int = SESSIONS_PER_CELL,
) -> list[dict[str, str]]:
    """Choose sessions balanced by sex and age band.

    A session qualifies when it is normal-labelled and every task in ``TASKS`` has
    both its speech and EGG member. Each speaker contributes their lowest session id.
    Within each sex x age-band cell, sessions are ordered by a fixed hash of the id
    and the first ``per_cell`` are kept.
    """
    first_session: dict[str, Mapping[str, str]] = {}
    for row in overview:
        if row["AufnahmeTyp"] != "n" or row["Geschlecht"] not in SEXES:
            continue
        session = row["AufnahmeID"]
        if not all(name in members for task in TASKS for name in member_names(session, task)):
            continue
        speaker = row["SprecherID"]
        current = first_session.get(speaker)
        if current is None or int(session) < int(current["AufnahmeID"]):
            first_session[speaker] = row
    cells: dict[tuple[str, str], list[dict[str, str]]] = {}
    for row in first_session.values():
        selected = {
            "session": row["AufnahmeID"],
            "sex": SEXES[row["Geschlecht"]],
            "age_band": age_band(row["AufnahmeDatum"], row["Geburtsdatum"]),
        }
        cells.setdefault((selected["sex"], selected["age_band"]), []).append(selected)
    chosen: list[dict[str, str]] = []
    for cell in cells.values():
        cell.sort(key=lambda item: _shuffle_key(item["session"]))
        chosen.extend(cell[:per_cell])
    return sorted(chosen, key=lambda item: int(item["session"]))


def session_tasks(session: Mapping[str, str]) -> list[str]:
    """Return the tasks a committed session keeps, in ``TASKS`` order."""
    kept = set(session["tasks"].split())
    return [task for task in TASKS if task in kept]


def read_sessions(path: Path = SESSIONS_PATH) -> list[dict[str, str]]:
    """Return the committed sessions: id, sex, age band and the space-separated kept tasks."""
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def write_sessions(sessions: Iterable[Mapping[str, str]], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, SESSION_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows({key: s[key] for key in SESSION_FIELDS} for s in sessions)


def selected_member_names(sessions: Iterable[Mapping[str, str]]) -> list[str]:
    return [
        name
        for s in sessions
        for task in session_tasks(s)
        for name in member_names(s["session"], task)
    ]


def member_rows(archive: zipfile.ZipFile, names: Iterable[str]) -> list[dict[str, Any]]:
    """Return name, CRC-32 and size for each member, sorted by name, from the central directory."""
    rows = []
    for name in sorted(names):
        info = archive.getinfo(name)
        rows.append({"name": name, "crc32": info.CRC, "size": info.file_size})
    return rows


def members_digest(rows: Iterable[Mapping[str, Any]]) -> str:
    """Return the SHA-256 that ``MEMBERS_SHA256`` pins for a set of member rows."""
    ordered = sorted(rows, key=lambda row: str(row["name"]))
    text = "".join(
        f"{row['name']}\t{int(row['crc32']):08x}\t{int(row['size'])}\n" for row in ordered
    )
    return hashlib.sha256(text.encode()).hexdigest()


def select_from_archive(
    archive: zipfile.ZipFile, per_cell: int = SESSIONS_PER_CELL
) -> tuple[list[dict[str, str]], dict[str, Any]]:
    """Choose the sessions from the remote archive's own index, with a summary and the pin.

    Each session keeps the tasks whose row ``is_scorable``; this reads every candidate's
    speech header and EGG member.
    """
    members = {info.filename: info for info in archive.infolist() if not info.is_dir()}
    overview = list(
        csv.DictReader(io.TextIOWrapper(io.BytesIO(archive.read(OVERVIEW_MEMBER)), "utf-8"))
    )
    sessions = select_sessions(overview, members, per_cell)
    for session in sessions:
        kept = []
        for task in TASKS:
            speech, egg = member_names(session["session"], task)
            with archive.open(speech) as handle:
                head = handle.read(CSL_HEAD_BYTES)
            if is_scorable(head, members[speech].file_size, archive.read(egg)):
                kept.append(task)
        session["tasks"] = " ".join(kept)
    cells = Counter(f"{s['sex']}:{s['age_band']}" for s in sessions)
    rows = Counter(f"{TASKS[t]}:{s['sex']}" for s in sessions for t in session_tasks(s))
    summary = {
        "pair_audit": audit_pairs(members),
        "overview_sessions": len(overview),
        "sessions_in_archive": len({name.split("/", 1)[0] for name in members if "/" in name}),
        "sessions_by_cell": dict(sorted(cells.items())),
        "rows": sum(rows.values()),
        "rows_by_class_and_sex": dict(sorted(rows.items())),
        "members_sha256": members_digest(member_rows(archive, selected_member_names(sessions))),
    }
    return sessions, summary


def entry_id(session: str, task: str) -> str:
    return f"svd-{session}-{task.replace('_', '-')}"


def corpus_entries(sessions: Iterable[Mapping[str, str]]) -> tuple[CorpusEntry, ...]:
    """Turn the committed sessions into one benchmark corpus entry per kept task."""
    entries = []
    for row in sessions:
        for task in session_tasks(row):
            task_class = TASKS[task]
            speech, egg = member_names(row["session"], task)
            entries.append(
                CorpusEntry(
                    entry_id=entry_id(row["session"], task),
                    dataset="svd",
                    archive_key="svd_healthy",
                    source_name=speech,
                    speaker_id=f"svd-session-{row['session']}",
                    language="de",
                    bucket=f"svd_{task_class}",
                    expected_stressor=f"{task_class} sustained vowel with paired EGG",
                    tags=("svd", "egg_reference", task_class, row["sex"], row["age_band"], task),
                    license_note=f"SVD {LICENSE}; Pützer and Barry, Saarland University; attribute",
                    reference_source={
                        "kind": REFERENCE_KIND,
                        "corpus": "Saarbrücken Voice Database",
                        "dataset_doi": DATASET_DOI,
                        "license_spdx": LICENSE,
                        "archive_url": HEALTHY_ZIP_URL,
                        "members_sha256": MEMBERS_SHA256,
                        "speech_member": speech,
                        "egg_member": egg,
                        "session": row["session"],
                        "task": task,
                        "task_class": task_class,
                        "sex": row["sex"],
                        "age_band": row["age_band"],
                    },
                )
            )
    return tuple(entries)


def egg_path(raw_path: Path) -> Path:
    return raw_path.with_name(f"{raw_path.stem}-egg.egg")


def provenance_path(raw_path: Path) -> Path:
    return raw_path.with_name(f"{raw_path.stem}.svd.provenance.json")


def is_entry_materialized(raw_path: Path) -> bool:
    return all(path.exists() for path in (raw_path, egg_path(raw_path), provenance_path(raw_path)))


def materialize_entries(
    spec: ArchiveSpec,
    entries: Iterable[tuple[CorpusEntry, Path]],
    member_manifest: Path,
) -> None:
    """Check the archive against the pin, then fetch each entry's speech and EGG members.

    The selected members' names, CRC-32 and sizes go to ``member_manifest``; zipfile
    checks each member's CRC-32 as it decompresses.
    """
    with open_remote_zip(spec.url) as archive:
        rows = member_rows(archive, selected_member_names(read_sessions(SESSIONS_PATH)))
        digest = members_digest(rows)
        if digest != MEMBERS_SHA256:
            raise ValueError(
                f"SVD archive members changed: sha256 {digest}, pinned {MEMBERS_SHA256}"
            )
        _write_json_atomic(
            member_manifest,
            {
                "schema": MEMBER_MANIFEST_SCHEMA,
                "archive_url": spec.url,
                "archive_md5": HEALTHY_ZIP_MD5,
                "members_sha256": digest,
                "members": rows,
            },
        )
        for entry, raw_path in entries:
            source: dict[str, Any] = entry.reference_source or {}
            speech = archive.read(source["speech_member"])
            egg = archive.read(source["egg_member"])
            speech_samples, speech_rate = csl.read_csl(speech)
            egg_samples, egg_rate = csl.read_csl(egg)
            if speech_rate != egg_rate or speech_samples.size != egg_samples.size:
                raise ValueError(
                    f"{entry.entry_id}: speech {speech_samples.size} samples at {speech_rate} Hz, "
                    f"EGG {egg_samples.size} samples at {egg_rate} Hz"
                )
            _write_bytes_atomic(egg_path(raw_path), egg)
            _write_bytes_atomic(
                provenance_path(raw_path),
                json.dumps(
                    {
                        "archive_key": spec.key,
                        "archive_url": spec.url,
                        "archive_md5": HEALTHY_ZIP_MD5,
                        "members_sha256": digest,
                        "entry_id": entry.entry_id,
                        "speech_member": source["speech_member"],
                        "egg_member": source["egg_member"],
                        "speech_sha256": hashlib.sha256(speech).hexdigest(),
                        "egg_sha256": hashlib.sha256(egg).hexdigest(),
                        "sample_rate_hz": speech_rate,
                        "downloaded_at": datetime.now(UTC).isoformat(),
                        "license_spdx": LICENSE,
                    },
                    indent=2,
                    sort_keys=True,
                ).encode(),
            )
            # The speech file goes last: download.py treats its presence as "done".
            _write_bytes_atomic(raw_path, speech)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    select = commands.add_parser("select", help="Rewrite the committed session list.")
    select.add_argument("--per-cell", type=int, default=SESSIONS_PER_CELL)
    select.add_argument("--out", type=Path, default=SESSIONS_PATH)
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    with open_remote_zip() as archive:
        sessions, summary = select_from_archive(archive, args.per_cell)
    write_sessions(sessions, args.out)
    print(json.dumps(summary, indent=2))
    if summary["members_sha256"] != MEMBERS_SHA256:
        print(f"Set MEMBERS_SHA256 to {summary['members_sha256']}")


if __name__ == "__main__":
    main()
