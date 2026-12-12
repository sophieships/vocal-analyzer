"""Measure contact and acoustic descriptors on aligned, nonoverlapping excerpts."""

from __future__ import annotations

import math
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from itertools import islice
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import parselmouth

from benchmarks.archive_cache import download_archive
from benchmarks.reporting import write_json
from benchmarks.validation import openglot
from benchmarks.validation.arctic_egg_derive import acoustic_delay
from benchmarks.validation.egg_contact import contact_track
from benchmarks.validation.openglot_report import measure_pressure
from benchmarks.validation.vocal_weight_inputs import Recording, recordings
from vocal_analyzer.engine.audio import preprocess_audio
from vocal_analyzer.engine.voice_quality import _CPPS_PITCH_CEILING_HZ, _CPPS_PITCH_FLOOR_HZ

# Sign of the closure peak in dEGG, as in egg_f0.closure_instants.
CLOSURE_POLARITY = {"svd": 1, "ptdb": 1, "arctic": -1}


@dataclass(frozen=True)
class Unit:
    speaker: str
    item: str
    vowel: str
    f0: float
    level: float
    cq: float | None
    values: dict[str, float]
    start: float | None = None


def _unit(
    sound: parselmouth.Sound,
    speaker: str,
    item: str,
    vowel: str,
    f0: float,
    cq: float | None,
    start: float | None = None,
) -> Unit:
    rms = float(np.sqrt(np.mean(sound.values**2)))
    normalized = parselmouth.Sound(sound.values[0] * (0.05 / rms), sound.sampling_frequency)
    readings, a3 = measure_pressure(normalized)
    readings["h1_a3_db"] = a3
    if not _CPPS_PITCH_FLOOR_HZ <= f0 <= _CPPS_PITCH_CEILING_HZ:
        readings["cpps_db"] = None
    values = {
        key: value for key, value in readings.items() if value is not None and math.isfinite(value)
    }
    return Unit(speaker, item, vowel, f0, 20 * math.log10(rms), cq, values, start)


def _recording_rows(record: Recording) -> list[Unit]:
    corpus = record.speaker.partition(":")[0]
    track = contact_track(record.egg, record.rate, polarity=CLOSURE_POLARITY[corpus])
    if track is None:
        return []
    sound = preprocess_audio(parselmouth.Sound(record.mic, record.rate))
    args = record.speaker, record.item, record.vowel
    rows = []
    if record.vowel:
        rows.append(_unit(sound, *args, float(np.median(track.f0)), float(np.median(track.cq))))
    delay = acoustic_delay(record.mic, track.closures, record.rate)
    if delay is None:
        return rows
    # Thirteen consecutive 40 ms frames span 160 ms at the reference hop.
    i = 0
    while i + 12 < len(track.times):
        start = track.times[i] - 0.02 + delay
        if (
            start < 0
            or start + 0.16 > sound.duration
            or track.times[i + 12] - track.times[i] > 0.121
        ):
            i += 1
            continue
        excerpt = sound.extract_part(start, start + 0.16)
        f0 = float(np.median(track.f0[i : i + 13]))
        cq = float(np.median(track.cq[i : i + 13]))
        rows.append(_unit(excerpt, *args, f0, cq, start))
        i = int(np.searchsorted(track.times, track.times[i] + 0.159))
    return rows


def _synthetic() -> list[Unit]:
    release, repository, count, digest = openglot.RELEASES[0]
    rows = []
    with ZipFile(download_archive(openglot.archive_spec(release, digest))) as archive:
        for row in openglot.index_stimuli(archive, repository, count):
            pressure, _ = openglot.read_pair(archive, row)
            vowel, f0, label = row["vowel"], row["nominal_f0_hz"], row["phonation"]
            assert vowel and f0 and label
            rows.append(_unit(pressure, "synthetic", label, vowel, f0, None))
    return rows


def measure(output: Path, workers: int) -> tuple[list[Unit], Counter[str]]:
    rows = _synthetic()
    counts: Counter[str] = Counter()
    inputs = recordings()
    with ProcessPoolExecutor(max_workers=workers) as pool:
        while batch := list(islice(inputs, workers * 4)):
            for record, units in zip(batch, pool.map(_recording_rows, batch), strict=True):
                counts[record.speaker] += 1
                rows.extend(units)
    write_json(output / "rows.json", {"inputs": dict(counts), "rows": [asdict(r) for r in rows]})
    return rows, counts
