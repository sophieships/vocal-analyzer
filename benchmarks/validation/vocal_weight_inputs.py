"""Pinned, paired microphone and EGG inputs for the contact benchmark."""

from __future__ import annotations

import csv
import hashlib
import zlib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from zipfile import ZipFile

import numpy as np

from benchmarks.archive_cache import download_archive
from benchmarks.validation import csl, ptdb_tug, svd
from benchmarks.validation.arctic_egg_derive import WAVEGG_ARCHIVES, read_wav
from vocal_analyzer.benchmark_reader.paths import CORPUS_DIR

SVD_DIGEST = "3b76b591c4045e8c86016d8bf3364f4de950d164cb44915b478e6dd939e25d87"


@dataclass(frozen=True)
class Recording:
    speaker: str
    item: str
    vowel: str
    mic: np.ndarray
    egg: np.ndarray
    rate: int


def _svd() -> Iterator[Recording]:
    root = CORPUS_DIR / "svd-egg-weight"
    pairs = [
        (row["session"], vowel, svd.member_names(row["session"], f"{vowel}_{task}"))
        for row in svd.read_sessions()
        for vowel in "aiu"
        for task in ("l", "n", "h", "lhl")
    ]
    names = [name for _, _, pair in pairs for name in pair]
    missing = [name for name in names if not (root / name).is_file()]
    if missing:
        with svd.open_remote_zip() as archive:
            if svd.members_digest(svd.member_rows(archive, names)) != SVD_DIGEST:
                raise ValueError("SVD archive members changed")
            for name in sorted(missing, key=lambda n: archive.getinfo(n).header_offset):
                ptdb_tug._write_bytes_atomic(root / name, archive.read(name))
    rows = []
    for name in names:
        data = (root / name).read_bytes()
        rows.append(dict(name=name, crc32=zlib.crc32(data), size=len(data)))
    if svd.members_digest(rows) != SVD_DIGEST:
        raise ValueError("SVD cached members changed")
    seen = set()
    for speaker, vowel, (audio, reference) in pairs:
        data = (root / audio).read_bytes()
        identity = speaker, hashlib.sha256(data).digest()
        if identity in seen:
            continue
        seen.add(identity)
        mic, rate = csl.read_csl(data)
        egg, egg_rate = csl.read_csl((root / reference).read_bytes())
        if egg_rate != rate:
            raise ValueError(f"Inconsistent rates for {audio}")
        yield Recording(f"svd:{speaker}", Path(audio).stem, vowel, mic / 32768, egg / 32768, rate)


def _ptdb(speaker: str, prompts: list[str], digest: str) -> Iterator[Recording]:
    root = CORPUS_DIR / "ptdb-egg-weight"
    pin = hashlib.sha256()
    missing = {}
    pairs = []
    for prompt in prompts:
        channels = []
        for url in (ptdb_tug.audio_url, ptdb_tug.egg_url):
            source = url(speaker, prompt)
            path = root / source.rsplit("/", 1)[1]
            if path.is_file():
                data = path.read_bytes()
            else:
                data, _, _ = ptdb_tug._fetch_bytes(source)
                missing[path] = data
            pin.update(hashlib.sha256(data).digest())
            channels.append(data)
        pairs.append((prompt, channels))
    if pin.hexdigest() != digest:
        raise ValueError(f"PTDB WAV digest mismatch for {speaker}")
    for path, data in missing.items():
        ptdb_tug._write_bytes_atomic(path, data)
    for prompt, channels in pairs:
        signals = []
        for data in channels:
            samples, rate = read_wav(data)
            if rate != 48000 or len(samples) != 1:
                raise ValueError(f"Unexpected PTDB layout for {speaker}/{prompt}")
            signals.append(samples[0])
        yield Recording(f"ptdb:{speaker}", prompt, "", signals[0], signals[1], 48000)


def recordings() -> Iterator[Recording]:
    yield from _svd()
    with Path(__file__).with_name("vocal_weight_prompts.csv").open() as handle:
        for row in csv.DictReader(handle):
            speaker = row["speaker"]
            prompts = row["prompts"].split()
            if row["corpus"] == "ptdb":
                yield from _ptdb(speaker, prompts, row["sha256"])
            else:
                with ZipFile(download_archive(WAVEGG_ARCHIVES[speaker])) as archive:
                    for prompt in prompts:
                        data = archive.read(f"cmu_us_{speaker}_arctic/orig/{prompt}.wav")
                        (mic, egg), rate = read_wav(data)
                        yield Recording(f"arctic:{speaker}", prompt, "", mic, egg, rate)
