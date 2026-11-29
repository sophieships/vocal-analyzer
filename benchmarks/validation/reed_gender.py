"""Public-file adapter for the Reed Gender and Language Project, release 1.1."""

from __future__ import annotations

import csv
import hashlib
import json
import re
from collections.abc import Iterable
from dataclasses import astuple, dataclass
from pathlib import Path
from typing import Any

from benchmarks.download_io import _fetch_json, _write_json_atomic
from benchmarks.models import ArchiveSpec
from benchmarks.transfer import download_with_retries, hash_file
from vocal_analyzer.benchmark_reader.paths import CORPUS_DIR

DATASET_DOI = "10.7910/DVN/M1EKER"
API = "https://dataverse.harvard.edu/api"
VERSION_URL = f"{API}/datasets/55684/versions/1.1"
CACHE = CORPUS_DIR / "reed-gender"
INVENTORY_SHA256 = "c9c2e2561aabb40262156e77e2888241fb02b42f5ea992cb5d5513ef6d370316"
DEMOGRAPHICS_ID = 2784295
DEMOGRAPHICS_SHA256 = "67da3f0f7b6efa8adf8e28d328f6cb8ce8c95bd66239d352933b8c168a50852e"
MAX_SOURCE_BYTES = 12_000_000_000
GROUPS = ("non-binary", "woman", "man")
TASKS = ("WOR", "AFT", "RAI")
SPEAKER = r"C[0-9]{2}"
WAV_NAME = rf"{SPEAKER}_(?:EGG(?:_[12])?|WOR|AFT|RAI)\.wav"
COHORT_SIZE = 9


@dataclass(frozen=True, order=True)
class SourceFile:
    name: str
    file_id: int
    size_bytes: int
    md5: str


@dataclass(frozen=True)
class Speaker:
    speaker_id: str
    group: str
    egg: SourceFile
    speech: tuple[SourceFile, ...]


def public_wavs(files: Iterable[dict[str, Any]]) -> dict[str, SourceFile]:
    """Read only explicitly public WAVs with names in the study protocol."""
    public = {}
    for row in files:
        if row.get("restricted") is not False:
            continue
        name = row["label"]
        source = row["dataFile"]
        if source["contentType"] != "audio/wav" or not re.fullmatch(WAV_NAME, name):
            continue
        checksum = source["checksum"]
        if checksum["type"] != "MD5" or not re.fullmatch(r"[0-9a-f]{32}", checksum["value"]):
            raise ValueError(f"Invalid Dataverse checksum for {name}")
        if name in public:
            raise ValueError(f"Duplicate public WAV {name}")
        public[name] = SourceFile(name, source["id"], source["filesize"], checksum["value"])
    return public


def inventory_digest(wavs: dict[str, SourceFile]) -> str:
    rows = [astuple(source) for source in sorted(wavs.values())]
    return hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()


def select_cohort(
    demographic_rows: Iterable[dict[str, str]], wavs: dict[str, SourceFile]
) -> list[Speaker]:
    """Match the groups on the same tasks and single-file EGG capture."""
    eligible: dict[str, list[Speaker]] = {group: [] for group in GROUPS}
    seen = set()
    for row in demographic_rows:
        speaker_id, group = row["Participant"].strip(), row["Gender Identity"].strip().lower()
        if not re.fullmatch(SPEAKER, speaker_id):
            raise ValueError(f"Invalid participant code {speaker_id!r}")
        if speaker_id in seen:
            raise ValueError(f"Duplicate participant code {speaker_id}")
        seen.add(speaker_id)
        names = [f"{speaker_id}_{task}.wav" for task in ("EGG", *TASKS)]
        if group in eligible and all(name in wavs for name in names):
            egg, *speech = (wavs[name] for name in names)
            eligible[group].append(Speaker(speaker_id, group, egg, tuple(speech)))
        elif group == "non-binary":
            raise ValueError(f"Nonbinary participant {speaker_id} lacks the public task set")
    if len(eligible["non-binary"]) != COHORT_SIZE or any(
        len(group) < COHORT_SIZE for group in eligible.values()
    ):
        raise ValueError(f"Reed cohort needs {COHORT_SIZE} speakers in each group")
    return [
        speaker
        for group in eligible.values()
        for speaker in sorted(
            group,
            key=lambda item: hashlib.sha256(f"reed-gender-v1:{item.speaker_id}".encode()).digest(),
        )[:COHORT_SIZE]
    ]


def _verified_download(
    path: Path, *, file_id: int, digest: str, algorithm: str, size: int, query: str = ""
) -> Path:
    spec = ArchiveSpec(
        key=path.name,
        url=f"{API}/access/datafile/{file_id}{query}",
        format="pinned_http_files",
        expected_digest=digest,
        digest_algorithm=algorithm,
    )
    if not (
        path.is_file() and path.stat().st_size == size and hash_file(path, algorithm) == digest
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        download_with_retries(spec, path, max_bytes=size)
    return path


def load_cohort(cache: Path) -> list[Speaker]:
    path = cache / "release-1.1.json"
    payload = json.loads(path.read_text()) if path.exists() else _fetch_json(VERSION_URL)
    version = payload["data"]
    if (version["versionNumber"], version["versionMinorNumber"]) != (1, 1):
        raise ValueError("Expected Reed release 1.1")
    wavs = public_wavs(version["files"])
    if inventory_digest(wavs) != INVENTORY_SHA256:
        raise ValueError("Reed public inventory SHA-256 changed")
    if not any(
        row.get("restricted") is False and row["dataFile"]["id"] == DEMOGRAPHICS_ID
        for row in version["files"]
    ):
        raise ValueError("Reed demographics file is absent from the public release")
    if not path.exists():
        _write_json_atomic(path, payload)
    demographics = _verified_download(
        cache / "demographics.csv",
        file_id=DEMOGRAPHICS_ID,
        digest=DEMOGRAPHICS_SHA256,
        algorithm="sha256",
        size=5188,
        query="?format=original",
    )
    with demographics.open(newline="", encoding="utf-8-sig") as source:
        cohort = select_cohort(csv.DictReader(source), wavs)
    source_bytes = sum(
        file.size_bytes for speaker in cohort for file in (speaker.egg, *speaker.speech)
    )
    if source_bytes > MAX_SOURCE_BYTES:
        raise ValueError(f"Selected Reed WAVs exceed {MAX_SOURCE_BYTES} bytes")
    return cohort


def download_wav(cache: Path, source: SourceFile) -> Path:
    return _verified_download(
        cache / source.name,
        file_id=source.file_id,
        digest=source.md5,
        algorithm="md5",
        size=source.size_bytes,
    )
