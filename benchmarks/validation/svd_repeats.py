"""Previously studied SVD development sessions and their original calibration glides."""

from __future__ import annotations

import hashlib
import zlib
from collections import defaultdict
from itertools import product
from pathlib import Path

import numpy as np

from benchmarks.validation import avid, csl, svd, svd_cohorts
from benchmarks.validation.ptdb_tug import _write_bytes_atomic
from vocal_analyzer.benchmark_reader.paths import CORPUS_DIR

TASKS = tuple(f"{v}_{note}" for v, note in product("aiu", "nlh"))
HOLDS = "8f046ce64e90febe80b6ad9c6b48ef52af2ed7d0cec751d2c2bd9000eb2e77d7"
GLIDES = "0b0a357a721fc6e0d45e2fca447656c67e695e73ffe6efaef4724f6462cc2766"


def repeat_groups(catalog: svd_cohorts.Allocation) -> list[list[str]]:
    dev = {
        row["SprecherID"]
        for row in catalog.rows
        if catalog.split.get(row["AufnahmeID"]) == "development"
    }
    available = {name.split("/")[0] for name in catalog.members if name.endswith(".nsp")}
    groups = defaultdict(list)
    for row in catalog.rows:
        speaker, session = row["SprecherID"], row["AufnahmeID"]
        if speaker in dev and session in available and row["AufnahmeTyp"] == "n":
            groups[speaker].append(session)
    return [sorted(group, key=int) for group in groups.values() if len(group) > 1]


def recordings(
    metadata: Path, rate: int
) -> tuple[list[list[str]], dict[tuple[str, str], np.ndarray], set[tuple[str, str]]]:
    with svd_cohorts.data_archive(metadata / "data.tail") as archive:
        catalog = svd_cohorts.allocation(metadata / "voice_data.csv", archive)
        groups = repeat_groups(catalog)
        holds = [(s, task) for group in groups for s in group for task in TASKS]
        glides = [(group[0], f"{v}_lhl") for group in groups for v in "aiu"]
        names = {key: svd.member_names(*key)[0] for key in holds + glides}
        for keys, expected in ((holds, HOLDS), (glides, GLIDES)):
            selected = (names[key] for key in keys)
            if svd_cohorts.speech_digest(catalog.members, selected) != expected:
                raise ValueError("SVD repeat selection changed before audio access")

        audio = {}
        waveforms = defaultdict(list)
        for key, name in names.items():
            info = catalog.members[name]
            path = CORPUS_DIR / "svd-egg-weight" / name
            if not path.is_file():
                _write_bytes_atomic(path, archive.read(info))
            data = path.read_bytes()
            if len(data) != info.file_size or zlib.crc32(data) != info.CRC:
                raise ValueError("SVD repeat recording failed verification")
            pcm, source_rate = csl.read_csl(data)
            waveforms[hashlib.sha256(pcm).digest()].append(key)
            audio[key] = avid.resample(pcm / 32768, source_rate, rate).astype(np.float32)
    duplicates = {key for keys in waveforms.values() if len(keys) > 1 for key in keys}
    return groups, audio, duplicates
