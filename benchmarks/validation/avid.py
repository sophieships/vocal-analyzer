"""Read AVID v4 labels and locate the published speech segments in the stereo originals."""

from __future__ import annotations

import csv
import hashlib
import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from zipfile import ZipFile

import numpy as np

from benchmarks.models import ArchiveSpec

ARCHIVE = ArchiveSpec(
    key="avid_v4",
    url="https://zenodo.org/api/records/10524873/files/AVID.zip/content",
    format="zip",
    expected_digest="29ba169c288414ebd8a775cb25610aaa0023c11a71c25adf87ffa6985120da9c",
    note="Aalto Vocal Intensity Database v4, DOI 10.5281/zenodo.10524873.",
    license_spdx="CC-BY-4.0",
    commercial_use=True,
    redistribution="attribution",
)
ARCHIVES = {ARCHIVE.key: ARCHIVE}
ARCHIVE_SIZE_BYTES = 9_947_986_886
ORIGINAL_RATE_HZ = 44_100
SEARCH_RATE_HZ = 2_000
MIN_MATCH_SECONDS = 0.15
INTENSITIES = ("soft", "normal", "loud", "veryloud")
SEXES = ("female", "male")
RELEASE = "AVID/Repository 2"
LABEL_FILES = tuple(f"{RELEASE}/Metadata_with_labels_{task}.csv" for task in ("SENT", "PARA"))
LABEL_NAME = re.compile(r"sp(\d+)_s([12])_(sen|para)(\d+)_(soft|normal|loud|veryloud)(?: 2)?\.wav")
RAW_MEMBER = re.compile(r"AVID/Repository 1/Spk(\d+)_\d+\.wav")


@dataclass(frozen=True)
class Segment:
    filename: str
    speaker: int
    sex: str
    session: int
    task: str
    number: int
    intensity: str

    @property
    def member(self) -> str:
        directory = "SENT" if self.task == "sen" else "PARA"
        return f"{RELEASE}/{directory}/{self.filename}"


def parse_labels(lines: Iterable[str]) -> list[Segment]:
    """Validate labels and take the segment identity from the published filename."""
    segments = []
    for row in csv.DictReader(lines):
        filename = row["Filename"].strip()
        match = LABEL_NAME.fullmatch(filename)
        if match is None:
            raise ValueError(f"Invalid AVID segment filename {filename!r}")
        speaker, session, task, number, intensity = match.groups()
        sex = row["Gender"].strip().lower()
        if int(speaker) != int(row["Speaker_ID"]) or intensity != row["Intensity_category_label"]:
            raise ValueError(f"AVID filename and labels disagree for {filename}")
        if sex not in SEXES or not 1 <= int(number) <= (25 if task == "sen" else 2):
            raise ValueError(f"Invalid AVID sex or task number for {filename}")
        segments.append(
            Segment(filename, int(speaker), sex, int(session), task, int(number), intensity)
        )
    return segments


def select_segments(
    segments: Iterable[Segment], speakers_per_sex: int = 10
) -> dict[int, list[Segment]]:
    """Choose balanced speakers, sentences 1 to 5 per session and paragraph 1 in session 1."""
    sex_by_speaker: dict[int, str] = {}
    by_key: dict[tuple[int, int, str, int, str], list[Segment]] = defaultdict(list)
    for segment in segments:
        if sex_by_speaker.setdefault(segment.speaker, segment.sex) != segment.sex:
            raise ValueError(f"Inconsistent AVID sex labels for speaker {segment.speaker}")
        key = (segment.speaker, segment.session, segment.task, segment.number, segment.intensity)
        by_key[key].append(segment)

    order = sorted(
        sex_by_speaker, key=lambda speaker: hashlib.sha256(f"avid-v4:{speaker}".encode()).digest()
    )
    selected = {}
    for sex in SEXES:
        speakers = [speaker for speaker in order if sex_by_speaker[speaker] == sex][
            :speakers_per_sex
        ]
        if len(speakers) != speakers_per_sex:
            raise ValueError(f"Expected {speakers_per_sex} AVID speakers labeled {sex}")
        for speaker in speakers:
            requests = [(session, "sen", number) for session in (1, 2) for number in range(1, 6)]
            requests.append((1, "para", 1))
            matches = [
                by_key[speaker, session, task, number, intensity]
                for session, task, number in requests
                for intensity in INTENSITIES
            ]
            if any(len(group) != 1 for group in matches):
                raise ValueError(f"Duplicate or missing AVID cut for selected speaker {speaker}")
            selected[speaker] = [group[0] for group in matches]
    return selected


def originals_by_speaker(names: Iterable[str]) -> dict[int, list[str]]:
    """Index candidate stereo members, including both originals for the duplicated ID."""
    originals: dict[int, list[str]] = defaultdict(list)
    for name in sorted(names):
        if match := RAW_MEMBER.fullmatch(name):
            originals[int(match[1])].append(name)
    return originals


def read_wav(archive: ZipFile, name: str, channels: int) -> tuple[int, np.ndarray]:
    """Read PCM or float audio as (channels, samples), with no filesystem extraction."""
    from scipy.io import wavfile

    with archive.open(name) as source:
        rate, data = wavfile.read(source)
    samples = np.atleast_2d(data.T)
    rates = (ORIGINAL_RATE_HZ,) if channels == 2 else (16_000, ORIGINAL_RATE_HZ)
    if samples.shape[0] != channels or rate not in rates:
        raise ValueError(f"Unexpected rate ({rate} Hz) or channel count in {name}")
    return rate, samples


def float_samples(data: np.ndarray) -> np.ndarray:
    if np.issubdtype(data.dtype, np.signedinteger):
        return data.astype(np.float32) / float(-np.iinfo(data.dtype).min)
    if np.issubdtype(data.dtype, np.floating):
        return data.astype(np.float32)
    raise ValueError(f"Unsupported WAV sample type {data.dtype}")


def resample(values: np.ndarray, source_hz: int, target_hz: int) -> np.ndarray:
    from scipy.signal import resample_poly

    return np.asarray(resample_poly(values, target_hz, source_hz))


def match(samples: np.ndarray, clip: np.ndarray) -> tuple[int, float]:
    """Find the complete clip by absolute, locally normalized cross-correlation."""
    from scipy.signal import oaconvolve

    if not 0 < clip.size <= samples.size:
        raise ValueError("AVID clip must fit inside its original")
    clip = clip - clip.mean()
    cumulative = np.pad(np.cumsum(samples, dtype=np.float64), (1, 0))
    squares = np.pad(np.cumsum(np.square(samples), dtype=np.float64), (1, 0))
    totals = cumulative[clip.size :] - cumulative[: -clip.size]
    energy = squares[clip.size :] - squares[: -clip.size] - totals**2 / clip.size
    cross = oaconvolve(samples, clip[::-1], mode="valid")
    denominator = np.sqrt(np.maximum(energy, 0.0) * np.dot(clip, clip))
    scores = np.divide(
        np.abs(cross),
        denominator,
        out=np.zeros_like(denominator),
        where=denominator > 1e-5 * denominator.max(),
    )
    start = int(np.argmax(scores))
    return start, min(float(scores[start]), 1.0)


def _refine(
    original: np.ndarray, clip: np.ndarray, rate: int, coarse: int, block: slice
) -> tuple[int, int, np.ndarray]:
    """Refine one coarse offset against its seed and verify the entire cut locally."""
    from scipy.ndimage import uniform_filter1d

    sample_count = round(clip.size * ORIGINAL_RATE_HZ / rate)
    rough_start = min(
        max(0, round(coarse * ORIGINAL_RATE_HZ / SEARCH_RATE_HZ)), original.size - sample_count
    )
    margin = ORIGINAL_RATE_HZ // 200  # 5 ms on either side of the rough start.
    left = max(0, rough_start - margin)
    right = min(original.size, rough_start + sample_count + margin)
    window = resample(float_samples(original[left:right]), ORIGINAL_RATE_HZ, rate)
    lo, hi, _ = block.indices(clip.size)
    offset, _ = match(window[lo : hi + window.size - clip.size], clip[block])
    start = min(left + round(offset * ORIGINAL_RATE_HZ / rate), original.size - sample_count)
    mic = window[offset : offset + clip.size]
    width = rate // 20
    mic_mean = uniform_filter1d(mic, width)
    clip_mean = uniform_filter1d(clip, width)
    covariance = uniform_filter1d(mic * clip, width) - mic_mean * clip_mean
    mic_power = uniform_filter1d(mic**2, width) - mic_mean**2
    clip_power = uniform_filter1d(clip**2, width) - clip_mean**2
    denominator = np.sqrt(np.maximum(mic_power, 0) * np.maximum(clip_power, 0))
    verified = (denominator > 1e-10) & (np.abs(covariance) >= 0.90 * denominator)
    return start, start + sample_count, verified


def locate(
    original: np.ndarray, search_signal: np.ndarray, clip: np.ndarray, rate: int
) -> tuple[int, int, np.ndarray]:
    """Return original sample bounds and the locally verified portion of the release clip."""
    template = resample(clip, rate, SEARCH_RATE_HZ)
    coarse, _ = match(search_signal, template)
    best = _refine(original, clip, rate, coarse, slice(clip.size))
    verified_samples = int(best[2].sum())
    if verified_samples >= MIN_MATCH_SECONDS * rate:
        return best

    width = SEARCH_RATE_HZ // 5  # 200 ms seeds, at 100 ms intervals.
    for start in range(0, template.size - width + 1, width // 2):
        peak, _ = match(search_signal, template[start : start + width])
        block = slice(
            round(start * rate / SEARCH_RATE_HZ), round((start + width) * rate / SEARCH_RATE_HZ)
        )
        candidate = _refine(original, clip, rate, peak - start, block)
        count = int(candidate[2].sum())
        if count > verified_samples:
            best, verified_samples = candidate, count
    return best
