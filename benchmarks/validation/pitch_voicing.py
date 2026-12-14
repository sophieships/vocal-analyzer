"""Score the saved and fixed-lag pitch trackers against filtered Praat and EGG."""

from __future__ import annotations

import hashlib
import io
import json
import resource
import subprocess
import sys
from collections import Counter, defaultdict
from collections.abc import Iterator
from pathlib import Path
from tempfile import TemporaryDirectory
from time import process_time

import numpy as np
import parselmouth as pm

from benchmarks.resonance_scale.checks import add_noise
from benchmarks.validation import arctic_egg, prob_pitch, ptdb_tug
from benchmarks.validation.prob_pitch import RATE, Clip
from benchmarks.validation.prob_pitch_cache import INTERFERERS
from benchmarks.validation.reference_tracks import Track, nearest_frame_values
from benchmarks.validation.voicing_scores import Scores, counts, subsets, summarize
from vocal_analyzer.benchmark_reader.paths import CORPUS_DIR
from vocal_analyzer.engine.pitch import extract_pitch_frame_track

SCRIPT = Path(__file__).with_name("filtered.praat")


def targets() -> Iterator[tuple[str, list[tuple[str, Clip]]]]:
    speakers = [s for s, prompts in prob_pitch.PTDB_PROMPTS.items() for _ in prompts.split()]
    yield "ptdb", list(zip(speakers, prob_pitch._ptdb(prob_pitch.PTDB_PROMPTS), strict=True))
    yield (
        "arctic",
        list(zip((a.speaker_id for a in arctic_egg.ANCHORS), prob_pitch._arctic(), strict=True)),
    )


def mix_speech(x: np.ndarray, other: np.ndarray) -> np.ndarray:
    """Repeat or trim one competing speaker to a 5 dB whole-clip target advantage."""
    interference = np.resize(other, x.shape)
    scale = np.sqrt(np.mean(x**2) / np.mean(interference**2)) / 10 ** (5 / 20)
    return x + interference * scale


def filtered(binary: str, directory: Path, count: int) -> Iterator[Track]:
    output = subprocess.check_output(
        [binary, "--no-pref-files", "--no-plugins", "--run", SCRIPT, directory, str(count)]
    )
    values = np.loadtxt(io.BytesIO(output), ndmin=2)
    if set(values[:, 0]) != set(range(1, count + 1)):
        raise ValueError("Praat did not return the requested clips")
    for i in range(1, count + 1):
        times, hz = values[values[:, 0] == i, 1:].T
        if len(times) < 2 or not np.allclose(np.diff(times), 0.01, rtol=0, atol=1e-9):
            raise ValueError(f"Unexpected Praat frame spacing for clip {i}")
        if not np.isfinite(hz).all() or (hz < 0).any():
            raise ValueError(f"Invalid Praat frequency for clip {i}")
        yield Track(times, hz)


def prepare(
    directory: Path, clips: list[tuple[str, Clip]], condition: str, donors: dict[str, np.ndarray]
) -> str:
    rng = np.random.default_rng(42)
    digest = hashlib.sha256()
    for i, (_, clip) in enumerate(clips, 1):
        x = clip.sound.values[0]
        if condition == "noise":
            x = add_noise(x, 5, rng)
        elif condition == "quiet":
            x = x * 0.1
        elif condition != "clean":
            x = mix_speech(x, donors[condition])
        peak = np.abs(x).max()
        if peak >= 1:
            x = x * (0.99 / peak)
        path = directory / f"{i}.wav"
        pm.Sound(x, sampling_frequency=RATE).save(str(path), pm.SoundFileFormat.WAV_32)
        digest.update(path.read_bytes())
        ref = clip.reference
        digest.update(np.column_stack((ref.times_s, ref.hz)).astype("<f8").tobytes())
    return digest.hexdigest()


def child_cpu() -> float:
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_utime + usage.ru_stime


def run(
    binary: str,
    directory: Path,
    clips: list[tuple[str, Clip]],
    condition: str,
    donors: dict[str, np.ndarray],
) -> dict:
    digest = prepare(directory, clips, condition, donors)
    cpu: dict[str, float] = defaultdict(float)
    delays: dict[str, list[float]] = defaultdict(list)
    scores: dict[str, Scores] = defaultdict(lambda: defaultdict(lambda: defaultdict(Counter)))
    started = child_cpu()
    comparators = list(filtered(binary, directory, len(clips)))
    cpu["praat"] = child_cpu() - started
    seconds = 0.0
    for i, ((speaker, clip), praat) in enumerate(zip(clips, comparators, strict=True), 1):
        sound = pm.Sound(str(directory / f"{i}.wav"))
        seconds += sound.duration
        started = process_time()
        saved = extract_pitch_frame_track(sound)
        cpu["saved"] += process_time() - started
        tracks = {"praat": praat, "saved": Track(saved.times_s, saved.frequencies_hz)}
        for name, bounds in (
            ("practice", {"pitch_floor_hz": 75.0, "pitch_ceiling_hz": 600.0}),
            ("wide", {}),
        ):
            started = process_time()
            packets = list(prob_pitch._packets(sound.values[0], RATE, **bounds))
            cpu[name] += process_time() - started
            tracks[name] = prob_pitch._track([f for _, _, batch in packets for f in batch])
            _, _, elapsed, _ = prob_pitch.packet_timing(iter(packets))
            delays[name].extend(elapsed)

        ref = clip.reference
        estimates = {
            name: nearest_frame_values(track, ref.times_s) for name, track in tracks.items()
        }
        for group, mask in subsets(clip):
            for name, hz in estimates.items():
                scores[group][speaker][name].update(
                    counts(ref.hz[mask], hz[mask], estimates["praat"][mask])
                )
    return {
        "audio_and_reference_sha256": digest,
        "clips": len(clips),
        "speakers": len(scores["all"]),
        "masked_frames": sum(int(np.isnan(c.reference.hz).sum()) for _, c in clips),
        "cpu_ms_per_audio_second": {k: round(1000 * v / seconds, 3) for k, v in cpu.items()},
        "frame_delay_p95_ms": {k: round(float(np.percentile(v, 95)), 3) for k, v in delays.items()},
        "scores": {name: summarize(rows) for name, rows in scores.items()},
    }


def main() -> None:
    binary = sys.argv[1]
    version = subprocess.check_output([binary, "--version"], text=True).strip()
    if not version.startswith("Praat 7.0.03 "):
        raise ValueError(f"Expected Praat 7.0.03, got {version}")
    root = CORPUS_DIR / "ptdb-egg-weight"
    donors = {
        key: prob_pitch._sound(root / ptdb_tug.audio_source_name(key, prompt)).values[0]
        for key, prompt in INTERFERERS.items()
    }
    with TemporaryDirectory() as temp:
        results = {
            f"{name}_{condition}": run(binary, Path(temp), clips, condition, donors)
            for name, clips in targets()
            for condition in ("clean", "noise", "quiet", *donors)
        }
    print(
        json.dumps(
            {"version": version, "results": results}, sort_keys=True, indent=2, allow_nan=False
        )
    )


if __name__ == "__main__":
    main()
