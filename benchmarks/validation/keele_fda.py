"""Read the research-local KEELE mirror and original-host FDA archives as data."""

from __future__ import annotations

import tarfile
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

import numpy as np

from benchmarks import transfer
from benchmarks.models import ArchiveSpec
from benchmarks.paths import DOWNLOADS_DIR
from benchmarks.validation import arctic_egg_derive
from benchmarks.validation.reference_tracks import Track

CACHE = DOWNLOADS_DIR / "research-local"
SAMPLE_RATE_HZ = 20_000
HOP_S = 0.010
KEELE_PASSAGES = tuple(f"{sex}{index}nw0000" for sex in "fm" for index in range(1, 6))
FDA_UTTERANCES = tuple(
    (speaker, f"{speaker}{index:03d}") for speaker in ("rl", "sb") for index in range(1, 51)
)


@dataclass(frozen=True)
class CorpusArchive:
    spec: ArchiveSpec
    size_bytes: int

    def checked_path(self, directory: Path) -> Path:
        path = directory / self.spec.key
        if not path.is_file():
            raise FileNotFoundError(
                f"Missing {path}. See benchmarks/validation/CORPUS_SOURCING.md."
            )
        if path.stat().st_size != self.size_bytes:
            raise ValueError(f"Size mismatch for {path}: expected {self.size_bytes} bytes")
        transfer.verify_digest(self.spec, path)
        return path


KEELE = CorpusArchive(
    ArchiveSpec(
        key="KEELE.zip",
        url="https://zenodo.org/records/3921794/files/KEELE.zip?download=1",
        format="zip",
        expected_digest="0c0292cf7838cf837bc6515fdbcdced0f725a47d7281e0280afdd87dab9e88c8",
    ),
    size_bytes=22_782_212,
)
FDA = CorpusArchive(
    ArchiveSpec(
        key="fda_eval.tar.gz",
        url="https://www.cstr.ed.ac.uk/research/projects/fda/fda_eval.tar.gz",
        format="tar.gz",
        expected_digest="7f619d673c6ac09e698da9c57df76ad28f48638697fbfaf81db9759c6bd8b512",
    ),
    size_bytes=17_097_034,
)


@dataclass(frozen=True)
class Recording:
    id: str
    speaker: str
    sex: str
    speech: np.ndarray
    egg: np.ndarray
    # KEELE retains negative uncertainty codes; FDA has only voiced and unvoiced.
    reference: Track


def parse_keele_pitch(payload: bytes) -> Track:
    """Read KEELE's 100 Hz pitch array and restore its speech-only sentinel."""
    rows = np.load(BytesIO(payload), allow_pickle=False)
    if (
        not isinstance(rows, np.ndarray)
        or rows.ndim != 1
        or rows.dtype.names != ("time", "pitch")
        or len(rows) == 0
    ):
        raise ValueError("Expected a nonempty KEELE array with time and pitch fields")
    times = rows["time"].astype(float)
    hz = rows["pitch"].astype(float)
    if not np.allclose(times, np.arange(len(rows)) * HOP_S, atol=1e-9, rtol=0):
        raise ValueError("Expected KEELE timestamps on the 10 ms grid starting at zero")
    if not np.isfinite(hz).all():
        raise ValueError("Expected finite KEELE pitch labels")
    # The mirror's period-to-Hz conversion applies 20,000 / period to the
    # original -1 speech-only flag as well as actual period measurements.
    hz[hz == -SAMPLE_RATE_HZ] = -1.0
    return Track(times, hz)


def parse_fda_fx(text: str) -> list[Track]:
    """Read FDA's XMG event pairs in seconds and Hz, preserving explicit contour breaks."""
    _, separator, body = text.partition("\f")
    if not separator:
        raise ValueError("FDA XMG header is missing its form-feed terminator")

    segments: list[Track] = []
    times: list[float] = []
    values: list[float] = []
    previous_ms = -1.0
    for line in body.splitlines():
        line = line.strip()
        if not line:
            continue
        if line == "=":
            if times:
                segments.append(Track(np.asarray(times), np.asarray(values)))
                times, values = [], []
            continue
        time_ms, hz = map(float, line.split())
        if not (np.isfinite(time_ms) and np.isfinite(hz) and time_ms >= 0 and hz > 0):
            raise ValueError("FDA events require finite nonnegative times and positive F0")
        if time_ms <= previous_ms:
            raise ValueError("FDA event times must increase across the file")
        previous_ms = time_ms
        times.append(time_ms / 1000)
        values.append(hz)
    if times:
        segments.append(Track(np.asarray(times), np.asarray(values)))
    return segments


def fda_on_grid(segments: list[Track], times_s: np.ndarray) -> np.ndarray:
    """Interpolate within each contour segment. Gaps and times outside segments are unvoiced."""
    hz = np.zeros_like(times_s, dtype=float)
    for segment in segments:
        # Tolerance covers float rounding when a grid point is exactly at an event.
        inside = (times_s >= segment.times_s[0] - 1e-12) & (times_s <= segment.times_s[-1] + 1e-12)
        hz[inside] = np.interp(times_s[inside], segment.times_s, segment.hz)
    return hz


def decode_pcm16(payload: bytes, *, byte_order: str) -> np.ndarray:
    """Decode signed PCM relative to the full scale of its 16-bit storage words."""
    if not payload or len(payload) % 2:
        raise ValueError("Expected nonempty 16-bit PCM with complete samples")
    return np.frombuffer(payload, dtype=f"{byte_order}i2").astype(float) / 32_768


def _read_keele_wav(payload: bytes) -> np.ndarray:
    samples, rate = arctic_egg_derive.read_wav(payload)
    if samples.shape[0] != 1 or rate != SAMPLE_RATE_HZ:
        raise ValueError("Expected mono 16-bit KEELE WAV at 20 kHz")
    if not samples.size:
        raise ValueError("Expected nonempty KEELE WAV")
    return samples[0]


def keele_recordings(directory: Path = CACHE) -> Iterator[Recording]:
    """Yield the ten adult passages in the unmodified KEELE mirror."""
    with zipfile.ZipFile(KEELE.checked_path(directory)) as archive:
        for passage in KEELE_PASSAGES:
            prefix = f"KEELE/{passage}"
            speech = _read_keele_wav(archive.read(f"{prefix}/signal.wav"))
            egg = _read_keele_wav(archive.read(f"{prefix}/laryngograph.wav"))
            reference = parse_keele_pitch(archive.read(f"{prefix}/pitch.npy"))
            if len(speech) != len(egg) or reference.times_s[-1] >= len(speech) / SAMPLE_RATE_HZ:
                raise ValueError(f"KEELE waveforms or reference do not align for {passage}")
            yield Recording(passage, passage, passage[0], speech, egg, reference)


def _fda_members(path: Path) -> dict[str, bytes]:
    """Read the expected regular data members in one pass through the compressed tar."""
    names = {
        f"{speaker}/{utterance}.{extension}"
        for speaker, utterance in FDA_UTTERANCES
        for extension in ("sig", "lar", "fx")
    }
    payloads: dict[str, bytes] = {}
    with tarfile.open(path, "r|gz") as archive:
        for member in archive:
            if member.name not in names:
                continue
            if not member.isfile() or member.name in payloads:
                raise ValueError(f"Invalid or duplicate FDA member {member.name}")
            stream = archive.extractfile(member)
            if stream is None:
                raise ValueError(f"Could not read FDA member {member.name}")
            with stream:
                payloads[member.name] = stream.read()
    if missing := names - payloads.keys():
        raise ValueError(f"Missing FDA members: {', '.join(sorted(missing))}")
    return payloads


def fda_recordings(directory: Path = CACHE) -> Iterator[Recording]:
    """Yield the 100 FDA utterances with their reference projected onto a 10 ms grid."""
    payloads = _fda_members(FDA.checked_path(directory))
    for speaker, utterance in FDA_UTTERANCES:
        prefix = f"{speaker}/{utterance}"
        speech = decode_pcm16(payloads[f"{prefix}.sig"], byte_order=">")
        # FDA describes 12-bit sampling, but stored EGG words exceed that range.
        egg = decode_pcm16(payloads[f"{prefix}.lar"], byte_order=">")
        segments = parse_fda_fx(payloads[f"{prefix}.fx"].decode("ascii"))
        duration_s = len(speech) / SAMPLE_RATE_HZ
        if len(speech) != len(egg) or (segments and segments[-1].times_s[-1] >= duration_s):
            raise ValueError(f"FDA waveforms or reference do not align for {utterance}")
        times = np.arange(0.0, duration_s, HOP_S)
        reference = Track(times, fda_on_grid(segments, times))
        yield Recording(utterance, speaker, "f" if speaker == "sb" else "m", speech, egg, reference)
