"""Offline agreement check on stressed CMU ARCTIC vowels."""

from __future__ import annotations

import re
import tarfile
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.signal import find_peaks

from benchmarks.archive_cache import archive_path
from benchmarks.manifest_public import ARCHIVES
from benchmarks.transfer import verify_digest
from vocal_analyzer.engine.analyzer import prepare_analysis_workspace
from vocal_analyzer.engine.audio import load_audio
from vocal_analyzer.engine.pronunciation import VOWELS
from vocal_analyzer.engine.resonance_scale import harmonic_frames
from vocal_analyzer.engine.vowel_segments import measure_aligned_vowel_segments
from vocal_analyzer.models.timeline import AlignedVowelSegment


def stressed(text):
    """Festival stream items in segment order, with the recorded end times of the lab tier."""
    stress = re.findall(r"name syl ; stress (\d)", text)
    phones = re.findall(r"name (\w+) ; [^\n]*?\bend ([\d.]+) ;", text)
    vowels = []
    start = 0.0
    for name, end in phones:
        if name.upper() in VOWELS or name == "ax":
            vowels.append(AlignedVowelSegment(name, start, float(end)))
        start = float(end)
    if len(vowels) != len(stress):
        return []
    return [v for v, s in zip(vowels, stress, strict=True) if s == "1" and v.label != "ax"]


def sample(audio, text):
    work = prepare_analysis_workspace(load_audio(audio))
    analysis = work.formant_analysis
    if analysis is None:
        return
    for v in stressed(text):
        segments = measure_aligned_vowel_segments(
            [v],
            work.voiced_info,
            analysis.formant,
            sound_duration=work.sound.duration,
            ceiling_hz=analysis.formant_ceiling_hz,
        )
        if not segments or not (s := segments[0]).f3:
            continue
        # Restrict both methods to the same accepted tokens. Only full harmonic windows fit.
        track = work.pitch_frame_track
        times, f0 = np.asarray(track.times_s), np.asarray(track.frequencies_hz)
        inside = np.flatnonzero((f0 > 0) & (times >= v.start + 0.025) & (times <= v.end - 0.025))
        frames = harmonic_frames(
            work.sound.values[0], work.sound.sampling_frequency, f0, times, inside
        )
        if len(frames):
            hz = frames.f0_hz[:, None] * np.arange(1, frames.mask.shape[1] + 1)
            yield v.label, (s.f1, s.f2, s.f3), hz[frames.mask], frames.level_db[frames.mask]


def peaks(rows):
    """Pool harmonics across tokens, removing 6 dB/octave tilt before Gaussian smoothing."""
    hz = np.concatenate([r[1] for r in rows])
    levels = np.concatenate([r[2] for r in rows]) + 6 * np.log2(hz)
    grid = np.arange(150, 4001, 10)
    weights = np.exp(-0.5 * ((grid[:, None] - hz) / 90) ** 2)
    envelope = (weights @ levels) / weights.sum(axis=1)
    return grid[find_peaks(envelope, distance=30, prominence=2)[0][:3]]


def main():
    spec = ARCHIVES["cmu_slt"]
    path = archive_path(spec)
    verify_digest(spec, path)
    files = {}
    with tarfile.open(path, "r|bz2") as archive:
        for member in archive:
            name = Path(member.name)
            if name.suffix in (".utt", ".wav") and "arctic_a0001" <= name.stem <= "arctic_a0040":
                files[name.name] = archive.extractfile(member).read()
    groups = defaultdict(list)
    with TemporaryDirectory() as root:
        for name, data in sorted(files.items()):
            if name.endswith(".wav"):
                audio = Path(root) / name
                audio.write_bytes(data)
                for label, *row in sample(audio, files[audio.with_suffix(".utt").name].decode()):
                    groups[label].append(row)
    print("vowel tokens Burg_Hz envelope_Hz")
    for label, rows in sorted(groups.items()):
        if len(rows) >= 5:
            centers = np.median([row[0] for row in rows], axis=0).round().astype(int)
            print(label, len(rows), centers, peaks(rows))


if __name__ == "__main__":
    main()
