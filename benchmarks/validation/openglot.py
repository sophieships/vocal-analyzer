"""Read the research-local OPENGLOT releases as pressure/source pairs."""

from __future__ import annotations

import re
from io import BytesIO
from pathlib import PurePosixPath
from typing import NotRequired, TypedDict
from zipfile import ZipFile

import numpy as np
import parselmouth
from scipy.io import wavfile

from benchmarks.models import ArchiveSpec

SOURCE_URL = "https://research.spa.aalto.fi/projects/openglot/"
PAPER_DOI = "10.1016/j.specom.2019.01.005"
LICENSE = "LicenseRef-OPENGLOT-Research-Citation"

# WAV channel order. IV's EGG and glottal-area video are separate files.
CHANNEL_ROLES = {
    "I": ("pressure", "glottal_flow"),
    "II": ("pressure", "glottal_flow", "glottal_area"),
    "III": ("pressure", "lf_drive"),
    "IV": ("pressure",),
}
SAMPLE_RATES_HZ = {"I": 8_000, "II": 44_100, "III": 44_100, "IV": 44_100}
RELEASES = (
    ("I", "I", 336, "18035dd4aa8f2262ac23bc29fdd3158176852d586085f487e814944a94a26eab"),
    ("II_female", "II", 48, "b9dfa03d0a6ee5b2f308c37047acdf1a8f4d15ae04feca0ae9fbefeacdbee916"),
    ("II_male", "II", 48, "39c00b12327d2b2fe4739d781f8106c0e4ac9828174da89be46612cab76a9c78"),
    ("III", "III", 287, "5b5142fe018b5f27a85c71c166a885d07d33f42ae5f95829c5066f1123d20ee1"),
    ("IV", "IV", 60, "237d87cf28efce2eadad0db974938fade199f002db68408548aae127ca14bfe1"),
)

VOWEL = r"(?P<vowel>ae|a|e|i|o|u)"
MODEL = r"(?P<model>female|male)"
F0 = r"(?P<f0>[1-9][0-9]*)hz"
STEMS = {
    "I": rf"{VOWEL}_(?P<phonation>normal|breathy|creaky|whispery)_{F0}",
    "II": rf"{MODEL}_{VOWEL}_{F0}_(?P<phonation>small|medium|large)",
    "III": rf"{MODEL}_{VOWEL}_{F0}",
    "IV": (
        r"(?P<speaker>[fm]0[1-5])_(?P<phonation>normal|breathy)_(?P<register>low|medium|high)_mic"
    ),
}


class Stimulus(TypedDict):
    repository: str
    pressure_member: str
    phonation: str | None
    nominal_f0_hz: int | None
    vowel: str | None
    model: str | None
    register: str | None
    egg_member: str | None
    video_member: str | None


class MeasurementLeg(TypedDict):
    rate_hz: int
    pressure: dict[str, float | None]
    cpps_in_band: bool
    a3_harmonic: int | None
    source: NotRequired[dict[str, float | None]]
    projected_pressure_h1_h2_db: NotRequired[float | None]
    observed_transfer_h1_h2_db: NotRequired[float | None]


class MeasurementRow(Stimulus):
    source_f0_hz: float | None
    duration_s: float
    native: MeasurementLeg
    analysis: MeasurementLeg


def archive_spec(release: str, sha256: str) -> ArchiveSpec:
    return ArchiveSpec(
        key=f"openglot-{release.lower().replace('_', '-')}",
        url=f"{SOURCE_URL}Repository{release}.zip",
        format="zip",
        expected_digest=sha256,
        license_spdx=LICENSE,
    )


def parse_stimulus(repository: str, member: str) -> Stimulus:
    path = PurePosixPath(member)
    stem = path.stem.lower()
    match = re.fullmatch(STEMS[repository], stem)
    if path.suffix.lower() != ".wav" or match is None:
        raise ValueError(f"Unexpected OPENGLOT {repository} pressure member: {member}")
    fields = match.groupdict()
    f0 = fields.get("f0")
    speaker = fields.get("speaker")
    companion_stem = member[: -len("_mic.wav")] if speaker else None
    return Stimulus(
        repository=repository,
        pressure_member=member,
        phonation=fields.get("phonation"),
        nominal_f0_hz=int(f0) if f0 else None,
        vowel=fields.get("vowel"),
        model=("female" if speaker.startswith("f") else "male") if speaker else fields.get("model"),
        register=fields.get("register"),
        egg_member=f"{companion_stem}_EGG.wav" if companion_stem else None,
        video_member=f"{companion_stem}.avi" if companion_stem else None,
    )


def index_stimuli(archive: ZipFile, repository: str, expected: int) -> tuple[Stimulus, ...]:
    names = archive.namelist()
    if len(names) != len(set(names)):
        raise ValueError(f"Duplicate OPENGLOT {repository} ZIP member")
    rows = tuple(
        parse_stimulus(repository, name)
        for name in sorted(names)
        if name.lower().endswith("_mic.wav" if repository == "IV" else ".wav")
    )
    if len(rows) != expected:
        raise ValueError(
            f"OPENGLOT {repository}: expected {expected} pressure files, got {len(rows)}"
        )
    if repository == "IV":
        members = set(names)
        for row in rows:
            if row["egg_member"] not in members or row["video_member"] not in members:
                raise ValueError(f"Incomplete OPENGLOT IV trio for {row['pressure_member']}")
    return rows


def read_pair(
    archive: ZipFile, row: Stimulus
) -> tuple[parselmouth.Sound, parselmouth.Sound | None]:
    """Decode a single pinned WAV in memory, preserving its channel identities."""
    member = row["pressure_member"]
    sample_rate, samples = wavfile.read(BytesIO(archive.read(member)))
    repository = row["repository"]
    roles = CHANNEL_ROLES[repository]
    channels = samples[:, None] if samples.ndim == 1 else samples
    if sample_rate != SAMPLE_RATES_HZ[repository] or channels.shape[1] != len(roles):
        raise ValueError(f"Unexpected OPENGLOT WAV layout: {member}")
    # scipy left-justifies 24-bit PCM in int32, so dtype width also works for III.
    scale = 2 ** (np.iinfo(samples.dtype).bits - 1)
    channels = channels.astype(float) / scale
    pressure = parselmouth.Sound(channels[:, roles.index("pressure")], sample_rate)
    if repository == "IV":
        return pressure, None
    source_role = "lf_drive" if repository == "III" else "glottal_flow"
    source = parselmouth.Sound(channels[:, roles.index(source_role)], sample_rate)
    if repository == "II":
        # Paper section 2.3, segment D. F0/adduction are constant here.
        pressure = pressure.extract_part(0.70, 0.90)
        source = source.extract_part(0.70, 0.90)
    return pressure, source
