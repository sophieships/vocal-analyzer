"""Harmonic frames of each LibriSpeech speaker, read the way the engine reads a recording.

Every usable voiced frame of every selected utterance is kept (no frame cap). The frames
of one speaker are cached in ``CACHE_DIR/resonance_scale/harmonic-frames-v1/<split>/``;
a change to the engine's frame extraction needs that directory removed.
"""

from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import parselmouth

from benchmarks.resonance_scale.corpus import speaker_files
from vocal_analyzer.benchmark_reader.paths import CACHE_DIR
from vocal_analyzer.engine.audio import preprocess_audio
from vocal_analyzer.engine.pitch import extract_pitch_frame_track
from vocal_analyzer.engine.resonance_scale import HOP_S, HarmonicFrames, voiced_harmonic_frames

FRAMES_DIR = CACHE_DIR / "resonance_scale" / "harmonic-frames-v1"


@dataclass(frozen=True)
class SpeakerFrames:
    """One speaker's frames in file order, and the index into ``files`` of each frame."""

    frames: HarmonicFrames
    file_index: np.ndarray
    files: tuple[Path, ...]


def file_frames(path: Path) -> HarmonicFrames:
    """All usable voiced frames of one file, on a 10 ms track with adaptive pitch bounds."""
    sound = preprocess_audio(parselmouth.Sound(str(path)))
    track = extract_pitch_frame_track(sound, time_step=HOP_S)
    frames, _ = voiced_harmonic_frames(sound, track, max_frames=None)
    return frames


def _extract(job: tuple[Path, tuple[Path, ...]]) -> None:
    target, files = job
    parts = [file_frames(path) for path in files]
    partial = target.with_suffix(f".{os.getpid()}.tmp.npz")
    np.savez_compressed(
        partial,
        f0_hz=np.concatenate([p.f0_hz for p in parts]),
        level_db=np.concatenate([p.level_db for p in parts]),
        mask=np.concatenate([p.mask for p in parts]),
        file_index=np.concatenate([np.full(len(p), i, np.int16) for i, p in enumerate(parts)]),
    )
    partial.replace(target)


def speaker_frames(split: str, *, workers: int = 4) -> dict[str, SpeakerFrames]:
    """Each speaker's frames, extracting the speakers not cached yet."""
    files = speaker_files(split)
    out_dir = FRAMES_DIR / split
    out_dir.mkdir(parents=True, exist_ok=True)
    jobs = [(out_dir / f"{s}.npz", tuple(f)) for s, f in files.items()]
    pending = [job for job in jobs if not job[0].exists()]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        list(pool.map(_extract, pending))
    speakers = {}
    for (target, speaker_paths), speaker in zip(jobs, files, strict=True):
        with np.load(target) as z:
            frames = HarmonicFrames(z["f0_hz"], z["level_db"], z["mask"])
            speakers[speaker] = SpeakerFrames(frames, z["file_index"], speaker_paths)
    return speakers
