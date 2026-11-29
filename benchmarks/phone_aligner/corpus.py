"""LibriSpeech test-clean audio, its public MFA alignments, and the utterances the harness scores.

The reference phones are Montreal Forced Aligner output (Lugosch 2019, MFA's LibriSpeech acoustic
model): automatic labels, so every boundary number measures agreement with that aligner.
"""

from __future__ import annotations

import re
import shutil
import tarfile
from dataclasses import dataclass
from pathlib import Path
from typing import IO

from benchmarks.models import ArchiveSpec
from benchmarks.transfer import download_with_retries
from benchmarks.validation import svd
from vocal_analyzer.benchmark_reader.paths import CORPUS_DIR, DOWNLOADS_DIR
from vocal_analyzer.engine.alignment import parse_mfa_textgrid_words
from vocal_analyzer.models.transcription import TranscriptSegment

ARCHIVES = {
    "librispeech_test_clean": ArchiveSpec(
        key="librispeech_test_clean",
        url="https://www.openslr.org/resources/12/test-clean.tar.gz",
        format="tar.gz",
        expected_digest="32fa31d27d2e1cad72775fee3f4849a9",
        digest_algorithm="md5",
        license_spdx="CC-BY-4.0",
        commercial_use=True,
        redistribution="attribution",
        note="LibriSpeech test-clean, 40 speakers, 5.4 h (Panayotov et al. 2015, 346 MB).",
    ),
    "librispeech_alignments": ArchiveSpec(
        key="librispeech_alignments",
        url="https://zenodo.org/api/records/2619474/files/librispeech_alignments.zip/content",
        format="zip",
        expected_digest="2bab567d0ace651a4ba254e813629f46",
        digest_algorithm="md5",
        license_spdx="CC-BY-4.0",
        commercial_use=True,
        redistribution="attribution",
        note=(
            "MFA word and phone TextGrids for all of LibriSpeech (Lugosch 2019, 623 MB); the "
            "harness range-reads the 3.3 MB of test-clean members, checked by their CRC-32."
        ),
    ),
}
ALIGNMENTS_ZIP_BYTES = 623_023_332

ROOT = CORPUS_DIR / "phone-aligner"
_WORD_TIER = ("words",)
_PHONE_TIER = ("phones",)
_XMAX_RE = re.compile(r"^xmax = ([0-9.]+)", re.MULTILINE)


@dataclass(frozen=True)
class ReferencePhone:
    """One MFA phone (ARPAbet with stress digit) and the index of the word it belongs to."""

    label: str
    start: float
    end: float
    word_index: int


@dataclass(frozen=True)
class Utterance:
    utterance_id: str
    speaker_id: str
    audio_path: Path
    duration_s: float
    words: tuple[str, ...]
    reference_words: tuple[TranscriptSegment, ...]
    reference_phones: tuple[ReferencePhone, ...]


def archive_path(key: str) -> Path:
    spec = ARCHIVES[key]
    return DOWNLOADS_DIR / f"{key}.{spec.format}"


def fetch(spec: ArchiveSpec, destination: Path) -> Path:
    """Download ``spec`` to ``destination`` once; the digest is checked before the file appears."""
    if not destination.exists():
        destination.parent.mkdir(parents=True, exist_ok=True)
        download_with_retries(spec, destination)
    return destination


def materialize() -> Path:
    """Download test-clean, read its TextGrids out of the remote alignments ZIP, and extract
    both under ``ROOT``.

    Extraction writes into a temporary directory renamed into place, so a crash leaves nothing
    half-written and a rerun converges.
    """
    target = ROOT / "test-clean"
    if target.exists():
        return target
    staging = ROOT / "test-clean.partial"
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    with tarfile.open(
        fetch(ARCHIVES["librispeech_test_clean"], archive_path("librispeech_test_clean"))
    ) as tar:
        for member in tar.getmembers():
            if member.isfile() and member.name.startswith("LibriSpeech/test-clean/"):
                _write(staging / "audio" / Path(member.name).name, tar.extractfile(member))
    with svd.open_remote_zip(
        ARCHIVES["librispeech_alignments"].url, ALIGNMENTS_ZIP_BYTES
    ) as zipped:
        members = [
            info
            for info in zipped.infolist()
            if info.filename.startswith("test-clean/") and info.filename.endswith(".TextGrid")
        ]
        # In archive order the members are contiguous, so the reader's buffer serves most reads.
        for info in sorted(members, key=lambda member: member.header_offset):
            with zipped.open(info) as handle:
                _write(staging / "alignments" / Path(info.filename).name, handle)
    staging.rename(target)
    return target


def _write(path: Path, handle: IO[bytes] | None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as output:
        assert handle is not None
        shutil.copyfileobj(handle, output)


def transcripts(root: Path) -> dict[str, tuple[str, ...]]:
    """LibriSpeech's own transcripts, lower-cased, by utterance id."""
    result: dict[str, tuple[str, ...]] = {}
    for path in sorted((root / "audio").glob("*.trans.txt")):
        for line in path.read_text().splitlines():
            utterance_id, _, text = line.partition(" ")
            result[utterance_id] = tuple(text.lower().split())
    return result


def load_utterance(root: Path, utterance_id: str, words: tuple[str, ...]) -> Utterance | None:
    """Read one utterance; None when its TextGrid is missing or its words are not the transcript."""
    grid = root / "alignments" / f"{utterance_id}.TextGrid"
    if not grid.exists():
        return None
    reference_words = tuple(parse_mfa_textgrid_words(grid, tier_names=_WORD_TIER))
    if tuple(word.text for word in reference_words) != words:
        return None
    phones = []
    for phone in parse_mfa_textgrid_words(grid, tier_names=_PHONE_TIER):
        middle = (phone.start + phone.end) / 2
        index = next(
            (i for i, word in enumerate(reference_words) if word.start <= middle < word.end), None
        )
        if index is not None:
            phones.append(ReferencePhone(phone.text, phone.start, phone.end, index))
    match = _XMAX_RE.search(grid.read_text())
    return Utterance(
        utterance_id=utterance_id,
        speaker_id=utterance_id.split("-")[0],
        audio_path=root / "audio" / f"{utterance_id}.flac",
        duration_s=float(match.group(1)) if match else 0.0,
        words=words,
        reference_words=reference_words,
        reference_phones=tuple(phones),
    )


def select(
    utterances: list[Utterance], *, per_speaker: int, max_duration_s: float, limit: int
) -> list[Utterance]:
    """The first ``per_speaker`` utterances of each speaker by id (0 = all), then the first
    ``limit`` overall (0 = all). Utterances over ``max_duration_s`` are left out: Whisper aligns
    one 30 s window.
    """
    kept: dict[str, list[Utterance]] = {}
    for utterance in sorted(utterances, key=lambda u: u.utterance_id):
        if utterance.duration_s > max_duration_s:
            continue
        group = kept.setdefault(utterance.speaker_id, [])
        if per_speaker == 0 or len(group) < per_speaker:
            group.append(utterance)
    chosen = sorted((u for group in kept.values() for u in group), key=lambda u: u.utterance_id)
    return chosen[:limit] if limit else chosen
