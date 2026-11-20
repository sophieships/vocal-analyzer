"""Read the digest-pinned 1995 vowel corpus from the research-local cache."""

from __future__ import annotations

import fcntl
import io
import re
import zipfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import TypeVar

from benchmarks.models import ArchiveSpec
from benchmarks.paths import CORPUS_DIR
from benchmarks.transfer import download_with_retries, verify_digest

REVISION = "7fee5b548ad3898b1d0be3755253f1cb33ad083d"
ARCHIVE = ArchiveSpec(
    key="hillenbrand",
    url=f"https://raw.githubusercontent.com/santiagobarreda/hillenbrand_et_al_1995/{REVISION}"
    "/h95-alldata.zip",
    format="zip",
    expected_digest="2560548591e3a726c88549b6dc9d226995616c26874d601c69fee8b9eee9d730",
)
ARCHIVE_BYTES = 21_748_822
COARSE_PERCENTAGES = (20, 50, 80)
FINE_PERCENTAGES = tuple(range(10, 81, 10))
VOWELS = ("ae", "ah", "aw", "eh", "er", "ey", "ih", "iy", "oa", "oo", "uh", "uw")
VOWEL_ALIASES = {"ei": "ey"}
VOTE_COLUMNS = ("iy", "ih", "ey", "eh", "ae", "ah", "aw", "oa", "oo", "uw", "uh", "er")
GROUPS = {"m": "men", "w": "women", "b": "children", "g": "children"}
TOKEN_NAME = re.compile(r"([mwbg][0-9]{2})([a-z]{2})(?:\.w(?:av)?)?", re.IGNORECASE)

Readings = tuple[float | None, ...]
Row = TypeVar("Row")


@dataclass(frozen=True)
class Acoustics:
    source_name: str
    duration_ms: float | None
    f0_hz: float | None
    steady_hz: Readings
    contour_hz: dict[int, Readings]


@dataclass(frozen=True)
class Timing:
    source_name: str
    onset_ms: float
    offset_ms: float
    judge_1_ms: float
    judge_2_ms: float

    def at_percent_s(self, percent: int) -> float:
        return (self.onset_ms + (self.offset_ms - self.onset_ms) * percent / 100) / 1000

    def steady_window_s(self) -> tuple[float, float]:
        """Build a window around the judge marks, constrained to the vowel nucleus."""
        judges = sorted((self.judge_1_ms, self.judge_2_ms))
        width = min(max(judges[1] - judges[0], 40), self.offset_ms - self.onset_ms)
        start = min(max(sum(judges) / 2 - width / 2, self.onset_ms), self.offset_ms - width)
        return start / 1000, (start + width) / 1000


@dataclass(frozen=True)
class Identification:
    source_name: str
    correct_percent: float
    votes: dict[str, int]
    majority: str
    misidentified: bool


@dataclass(frozen=True)
class Token:
    token_id: str
    group: str
    vowel: str
    wav: bytes
    coarse: Acoustics
    fine: Acoustics
    timing: Timing
    identification: Identification


def _token_id(name: str) -> str:
    match = TOKEN_NAME.fullmatch(name.lower())
    if match is None:
        raise ValueError(f"Invalid corpus token: {name!r}")
    vowel = VOWEL_ALIASES.get(match[2], match[2])
    if vowel not in VOWELS:
        raise ValueError(f"Invalid corpus token: {name!r}")
    return match[1] + vowel


def _parse_table(text: str, parse_row: Callable[[list[str]], Row]) -> dict[str, Row]:
    rows: dict[str, Row] = {}
    for line_number, line in enumerate(text.splitlines(), 1):
        fields = line.split()
        if not fields or (not rows and not TOKEN_NAME.fullmatch(fields[0])):
            continue  # Skip the table's preamble and whitespace.
        try:
            token = _token_id(fields[0])
            if token in rows:
                raise ValueError(f"Duplicate token {token}")
            rows[token] = parse_row(fields)
        except ValueError as exc:
            raise ValueError(f"Invalid corpus row at line {line_number}: {exc}") from exc
    if not rows:
        raise ValueError("Corpus table has no data rows")
    return rows


def parse_acoustics(text: str, *, fine: bool = False) -> dict[str, Acoustics]:
    """Parse vowdata or bigdata without filling unmeasurable acoustic values."""
    percentages, steady_count = (FINE_PERCENTAGES, 3) if fine else (COARSE_PERCENTAGES, 4)

    def parse(fields: list[str]) -> Acoustics:
        if len(fields) != 3 + steady_count + 3 * len(percentages):
            raise ValueError(f"Wrong acoustic column count for {fields[0]}")
        duration, f0, *values = (float(value) or None for value in fields[1:])
        contour = {
            percent: tuple(values[start : start + 3])
            for start, percent in zip(range(steady_count, len(values), 3), percentages, strict=True)
        }
        return Acoustics(fields[0], duration, f0, tuple(values[:steady_count]), contour)

    return _parse_table(text, parse)


def parse_timing(text: str) -> dict[str, Timing]:
    def parse(fields: list[str]) -> Timing:
        start, end, judge_1, judge_2 = map(float, fields[1:])
        if not 0 <= start < end:
            raise ValueError(f"Invalid vowel bounds for {fields[0]}")
        return Timing(fields[0], start, end, judge_1, judge_2)

    return _parse_table(text, parse)


def parse_identifications(text: str) -> dict[str, Identification]:
    def parse(fields: list[str]) -> Identification:
        name = fields[0]
        if len(fields) not in (15, 16):
            raise ValueError(f"Wrong identification column count for {name}")
        majority, flag = VOWEL_ALIASES.get(fields[14], fields[14]), fields[15:]
        if majority not in VOWELS or flag not in ([], ["*"]):
            raise ValueError(f"Invalid listener vote for {name}")
        return Identification(
            name,
            float(fields[1]),
            dict(zip(VOTE_COLUMNS, map(int, fields[2:14]), strict=True)),
            majority,
            bool(flag),
        )

    return _parse_table(text, parse)


def corpus_archive() -> Path:
    """Get the verified ZIP once, including when runs share a cache."""
    directory = CORPUS_DIR / "research-local" / ARCHIVE.key
    directory.mkdir(parents=True, exist_ok=True)
    archive = directory / "h95-alldata.zip"
    with (directory / "download.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if archive.exists():
            verify_digest(ARCHIVE, archive)
        else:
            download_with_retries(ARCHIVE, archive, max_bytes=ARCHIVE_BYTES)
    return archive


def iter_tokens(path: Path) -> Iterator[Token]:
    """Join all annotations and stream approved WAV members without extraction."""
    with zipfile.ZipFile(path) as outer:
        coarse = parse_acoustics(outer.read("vowdata.dat").decode("ascii"))
        fine = parse_acoustics(outer.read("bigdata.dat").decode("ascii"), fine=True)
        timing = parse_timing(outer.read("timedata.dat").decode("ascii"))
        ids = parse_identifications(outer.read("iddata.dat").decode("ascii"))
        if any(coarse.keys() != table.keys() for table in (fine, timing, ids)):
            raise ValueError("Corpus sidecars do not cover the same tokens")
        remaining = set(coarse)
        for bundle in ("men.zip", "women.zip", "kids.zip"):
            with zipfile.ZipFile(io.BytesIO(outer.read(bundle))) as audio:
                for member in audio.infolist():
                    name = PurePosixPath(member.filename)
                    if name.suffix.lower() != ".wav":
                        continue
                    token = _token_id(name.name)
                    if token not in remaining:
                        raise ValueError(f"Unmatched or repeated WAV: {name}")
                    remaining.remove(token)
                    annotations = coarse[token], fine[token], timing[token], ids[token]
                    yield Token(
                        token, GROUPS[token[0]], token[3:], audio.read(member), *annotations
                    )
        if remaining:
            raise ValueError(f"Corpus is missing {len(remaining)} annotated WAVs")
