"""Select and materialize mic1 recordings from Edinburgh DataShare's VCTK 0.92 ZIP."""

from __future__ import annotations

import hashlib
import io
import json
import logging
import re
import tempfile
import zipfile
import zlib
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from threading import Lock

import parselmouth

from benchmarks.archive_cache import cached_file_matches, publish_with_receipt
from benchmarks.models import ArchiveSpec, CorpusEntry, SuiteManifest
from benchmarks.range_reader import RangeReader
from benchmarks.validation.ptdb_tug import _write_bytes_atomic
from vocal_analyzer.benchmark_reader.paths import CORPUS_DIR

SUITE = "vctk-continuity"
VERSION = "vctk-0.92-mic1-v1"
DOI = "10.7488/ds/2645"
ARCHIVE = ArchiveSpec(
    key="vctk_092",
    url="https://datashare.ed.ac.uk/server/api/core/bitstreams/535f4286-e54c-4038-838c-a02285e32cb2/content",
    format="vctk_zip",
    license_spdx="CC-BY-4.0",
    commercial_use=True,
    redistribution="attribution",
    note=f"Edinburgh DataShare, DOI {DOI}. Official ZIP64 index and selected mic1 members.",
)
ZIP_BYTES = 11_747_302_977
# Includes the ZIP64 central directory and end records.
INDEX_BYTES = 12_911_844
INDEX_SHA256 = "ff07294e20e89207c2620a5fb0ce8a404478268b80788ce29c6c9837ce2fafac"
SOURCE_RATE_HZ = 48_000
SPEAKER_INFO = "speaker-info.txt"
SPEAKERS_PER_SEX = {"F": 40, "M": 20}
RAINBOW = range(6, 25)
SENTENCES_PER_SPEAKER = 10
# Every txt/ member lies in the ZIP's first 4.6 MB, so one buffer fill reads them all.
TRANSCRIPT_BUFFER_BYTES = 8 * 1024 * 1024
logger = logging.getLogger(__name__)
_PRAAT_LOCK = Lock()


@dataclass(frozen=True)
class Speaker:
    id: str
    age_years: int
    sex: str
    accent: str


def parse_speakers(text: str) -> list[Speaker]:
    """Read the release's whitespace-delimited labels, ignoring region and comments."""
    lines = text.splitlines()
    if not lines or lines[0].split()[:4] != ["ID", "AGE", "GENDER", "ACCENTS"]:
        raise ValueError("Unrecognized VCTK speaker-info header")
    speakers: dict[str, Speaker] = {}
    for row in lines[1:]:
        fields = row.split()
        if not fields:
            continue
        if len(fields) < 4:
            raise ValueError(f"Incomplete VCTK speaker-info row: {row!r}")
        speaker, age, sex, accent = fields[:4]
        if not re.fullmatch(r"[ps][0-9]+", speaker) or sex not in SPEAKERS_PER_SEX:
            raise ValueError(f"Invalid VCTK ID or sex label in {row!r}")
        if speaker in speakers:
            raise ValueError(f"Duplicate VCTK speaker: {speaker}")
        speakers[speaker] = Speaker(speaker, int(age), sex, accent)
    return list(speakers.values())


def audio_member(speaker: str, number: int) -> str:
    return f"wav48_silence_trimmed/{speaker}/{speaker}_{number:03d}_mic1.flac"


def _eligible_sentences(speaker: str, names: Collection[str]) -> list[int]:
    return [
        number
        for number in range(1, 1000)
        if audio_member(speaker, number) in names and transcript_member(speaker, number) in names
    ]


def transcript_member(speaker: str, number: int) -> str:
    return f"txt/{speaker}/{speaker}_{number:03d}.txt"


def _words(text: str) -> tuple[str, ...]:
    return tuple(re.findall(r"[a-z0-9']+", text.lower()))


def speakers_with_joined_text(transcripts: Mapping[str, str]) -> set[str]:
    """Speakers whose Rainbow transcript has words before or after its sentence.

    A clip's sentence is the word sequence most speakers' transcripts share. Words a
    speaker misread inside the sentence are kept; a newspaper line joined to a clip is not.
    """
    readings: dict[str, list[tuple[str, tuple[str, ...]]]] = defaultdict(list)
    for member, text in transcripts.items():
        speaker, number = Path(member).stem.split("_")
        readings[number].append((speaker, _words(text)))
    joined = set()
    for clip in readings.values():
        sentence = Counter(words for _, words in clip).most_common(1)[0][0]
        for speaker, words in clip:
            opcodes = SequenceMatcher(None, sentence, words, autojunk=False).get_opcodes()
            if "insert" in (opcodes[0][0], opcodes[-1][0]):
                joined.add(speaker)
    return joined


def _sample_cells(cells: dict[str, list[Speaker]], count: int) -> list[Speaker]:
    if not len(cells) <= count <= sum(map(len, cells.values())):
        raise ValueError(f"Cannot allocate {count} VCTK speakers across the eligible accents")
    quotas = dict.fromkeys(sorted(cells), 1)
    for _ in range(count - len(quotas)):
        accent = max(
            (accent for accent in quotas if quotas[accent] < len(cells[accent])),
            key=lambda accent: len(cells[accent]) / (quotas[accent] + 1),
        )
        quotas[accent] += 1
    return [
        speaker
        for accent, quota in quotas.items()
        for speaker in sorted(
            cells[accent],
            key=lambda speaker: hashlib.sha256(f"{VERSION}:{speaker.id}".encode()).digest(),
        )[:quota]
    ]


def select_entries(
    speakers: Iterable[Speaker],
    names: Collection[str],
    transcripts: Mapping[str, str],
    counts: dict[str, int] = SPEAKERS_PER_SEX,
) -> tuple[CorpusEntry, ...]:
    cells: dict[str, dict[str, list[Speaker]]] = defaultdict(lambda: defaultdict(list))
    sentences: dict[str, list[int]] = {}
    joined = speakers_with_joined_text(transcripts)
    for speaker in speakers:
        available = _eligible_sentences(speaker.id, names)
        news = [number for number in available if number > RAINBOW.stop - 1]
        if (
            speaker.id not in joined
            and set(RAINBOW).issubset(available)
            and len(news) >= SENTENCES_PER_SPEAKER
        ):
            cells[speaker.sex][speaker.accent].append(speaker)
            sentences[speaker.id] = news[:SENTENCES_PER_SPEAKER]
    selected = sorted(
        (speaker for sex, count in counts.items() for speaker in _sample_cells(cells[sex], count)),
        key=lambda speaker: speaker.id,
    )
    entries = []
    for speaker in selected:
        entries.append(_entry(speaker, "rainbow", RAINBOW))
        entries.extend(
            _entry(speaker, f"{number:03d}", (number,)) for number in sentences[speaker.id]
        )
    return tuple(entries)


def _entry(speaker: Speaker, label: str, numbers: Iterable[int]) -> CorpusEntry:
    members = [audio_member(speaker.id, number) for number in numbers]
    rainbow = label == "rainbow"
    entry_id = f"vctk-{speaker.id}-{label}"
    return CorpusEntry(
        entry_id=entry_id,
        dataset="vctk",
        archive_key=ARCHIVE.key,
        source_name=f"{entry_id}.wav" if rainbow else members[0],
        speaker_id=speaker.id,
        language="en",
        bucket="rainbow" if rainbow else "sentence",
        expected_stressor="Read connected speech at 48 kHz",
        recording_conditions={
            "sex": speaker.sex,
            "accent": speaker.accent,
            "age_years": speaker.age_years,
            "microphone": "mic1",
            "source_sample_rate_hz": SOURCE_RATE_HZ,
        },
        reference_source={
            "kind": "continuity",
            "dataset_doi": DOI,
            "zip_index_sha256": INDEX_SHA256,
            "audio_members": members,
        },
    )


def _source_dir() -> Path:
    return CORPUS_DIR / SUITE / VERSION


def _zip_index(url: str) -> bytes:
    path = _source_dir() / "zip-index.bin"
    cached = path.is_file()
    if cached:
        tail = path.read_bytes()
    else:
        with RangeReader(url, ZIP_BYTES) as source:
            source.seek(ZIP_BYTES - INDEX_BYTES)
            tail = source.read(INDEX_BYTES)
    digest = hashlib.sha256(tail).hexdigest()
    if digest != INDEX_SHA256:
        raise ValueError(f"VCTK ZIP index SHA-256 is {digest}, expected {INDEX_SHA256}")
    if not cached:
        _write_bytes_atomic(path, tail)
    return tail


def build_manifest() -> SuiteManifest:
    """Resolve the cohort from the pinned ZIP index, speaker sidecar and Rainbow transcripts."""
    index = _zip_index(ARCHIVE.url)
    sidecar = _source_dir() / SPEAKER_INFO
    with (
        io.BufferedReader(RangeReader(ARCHIVE.url, ZIP_BYTES, tail=index), 128 * 1024) as source,
        zipfile.ZipFile(source) as archive,
    ):
        if sidecar.is_file():
            metadata = sidecar.read_bytes()
        else:
            metadata = archive.read(SPEAKER_INFO)
            _write_bytes_atomic(sidecar, metadata)
        if zlib.crc32(metadata) != archive.getinfo(SPEAKER_INFO).CRC:
            raise ValueError("VCTK speaker-info CRC-32 mismatch")
        speakers = parse_speakers(metadata.decode())
        names = set(archive.namelist())
    transcripts = _rainbow_transcripts(index, speakers, names)
    entries = select_entries(speakers, names, transcripts)
    return SuiteManifest(
        name=SUITE, version=VERSION, archives={ARCHIVE.key: ARCHIVE}, entries=entries
    )


def _rainbow_transcripts(
    index: bytes, speakers: Iterable[Speaker], names: Collection[str]
) -> dict[str, str]:
    """Read every speaker's Rainbow transcripts once, then check the cache by CRC-32."""
    path = _source_dir() / "rainbow-transcripts.json"
    members = [
        member
        for speaker in speakers
        for number in RAINBOW
        if (member := transcript_member(speaker.id, number)) in names
    ]
    reader = RangeReader(ARCHIVE.url, ZIP_BYTES, tail=index)
    with (
        io.BufferedReader(reader, TRANSCRIPT_BUFFER_BYTES) as source,
        zipfile.ZipFile(source) as archive,
    ):
        if path.is_file():
            transcripts = json.loads(path.read_text())
        else:
            transcripts = {member: archive.read(member).decode() for member in members}
            _write_bytes_atomic(path, json.dumps(transcripts, indent=1).encode())
        if sorted(transcripts) != sorted(members) or any(
            zlib.crc32(transcripts[member].encode()) != archive.getinfo(member).CRC
            for member in members
        ):
            raise ValueError(f"VCTK transcript cache {path} does not match the ZIP index")
    return transcripts


def _read_flac(archive: zipfile.ZipFile, member: str) -> bytes:
    data = archive.read(member)
    if len(data) < 42 or data[:4] != b"fLaC" or data[4] & 127 or data[5:8] != b"\x00\x00\x22":
        raise ValueError(f"VCTK member {member} has no FLAC STREAMINFO block")
    streaminfo = int.from_bytes(data[18:26], "big")
    rate, channels, bits = (
        streaminfo >> 44,
        ((streaminfo >> 41) & 7) + 1,
        ((streaminfo >> 36) & 31) + 1,
    )
    if (rate, channels, bits) != (SOURCE_RATE_HZ, 1, 16):
        raise ValueError(f"VCTK member {member} is {rate} Hz, {channels} channels, {bits} bits")
    return data


def _materialize_recording(archive: zipfile.ZipFile, entry: CorpusEntry, target: Path) -> None:
    members = (entry.reference_source or {}).get("audio_members")
    if not isinstance(members, list) or not members:
        raise ValueError(f"VCTK entry {entry.entry_id} has no source members")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=f"{target.stem}-") as scratch:
        if len(members) == 1:
            recording = Path(scratch) / target.name
            recording.write_bytes(_read_flac(archive, members[0]))
        else:
            paths = []
            for number, member in enumerate(members):
                clip = Path(scratch) / f"{number}.flac"
                clip.write_bytes(_read_flac(archive, member))
                paths.append(clip)
            recording = Path(scratch) / "rainbow.wav"
            # Download workers can run concurrently. Keep Praat calls serial.
            with _PRAAT_LOCK:
                sound = parselmouth.Sound.concatenate(
                    [parselmouth.Sound(str(path)) for path in paths]
                )
                sound.save(str(recording), parselmouth.SoundFileFormat.WAV)
        publish_with_receipt(recording, target, entry.reference_source or {})


def materialize_entries(
    spec: ArchiveSpec, targets: list[tuple[CorpusEntry, Path]], *, force: bool = False
) -> None:
    """Fetch only selected members using bounded workers sharing the pinned index bytes."""
    by_speaker: dict[str, list[tuple[CorpusEntry, Path]]] = defaultdict(list)
    for entry, path in targets:
        if force or not cached_file_matches(path, entry.reference_source or {}):
            by_speaker[entry.speaker_id].append((entry, path))
    if not by_speaker:
        return
    index = _zip_index(spec.url)
    speakers = list(by_speaker)
    workers = min(6, len(speakers))

    def fetch_batch(batch: list[str]) -> None:
        with (
            io.BufferedReader(RangeReader(spec.url, ZIP_BYTES, tail=index), 128 * 1024) as source,
            zipfile.ZipFile(source) as archive,
        ):
            for speaker in batch:
                for entry, path in by_speaker[speaker]:
                    _materialize_recording(archive, entry, path)
                logger.info("Cached VCTK mic1 recordings for %s", speaker)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(fetch_batch, (speakers[i::workers] for i in range(workers))))
