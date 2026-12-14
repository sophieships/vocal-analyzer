"""Replay the calibrated same-note drill on synthetic vowels and cached SVD sessions.

Run ``python -m benchmarks.contrast_replay`` from a checkout with the native binding
and web development dependencies. Use ``--sessions 0`` for synthetic controls alone.
The SVD inputs are the paired-vowel cache from the vocal weight benchmark.
Run ``make bench-resonance-replay`` to build and check the research examples.
Then add ``--ablate`` to compare shared pitch, weighted tilt and common support
together against the original fit on the same clips in both orders.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import subprocess
from collections import Counter, defaultdict
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from itertools import chain
from pathlib import Path
from typing import Any

import numpy as np
import parselmouth
import vocal_analyzer_core

from benchmarks.tube.render import render
from benchmarks.tube.shapes import SHAPES, tract
from benchmarks.tube.source import SourceSpec
from benchmarks.validation import avid, csl, svd
from benchmarks.validation.svd_cohorts import contrast_sessions
from vocal_analyzer.benchmark_reader.paths import CORPUS_DIR, REPO_ROOT

EXAMPLES = Path(os.environ.get("CARGO_TARGET_DIR", REPO_ROOT / "rust/target")) / "release/examples"
RATE = 48_000
HOP = 960
LIBRARY = json.loads(
    vocal_analyzer_core.exercise_library_json('{"key":"feminine_reference","pitches":[]}')
)
CONFIG = {
    "schema_version": "realtime-config-v1",
    "sample_rate_hz": RATE,
    "exercise": next(x for x in LIBRARY["items"] if x["id"] == "resonance-contrast"),
    "enabled_metrics": ["levels", "pitch", "sibilants", "resonance", "resonance_scale"],
}
PITCHES = (110, 140, 170, 200, 230, 260, 290, 320, 350)


@dataclass(frozen=True)
class Pair:
    condition: str
    vowel: str
    glide: np.ndarray
    first: np.ndarray
    second: np.ndarray


def _tube_pairs(pitches: tuple[int, ...]) -> Iterator[Pair]:
    def synth(cm: float, pitch: float | None) -> np.ndarray:
        shape = tract(SHAPES["a"], cm)
        duration = 1.2 if pitch is None else 0.8
        voice = render(
            lambda _: shape,
            lambda t: 130 + 45 * t / duration if pitch is None else pitch,
            SourceSpec(rd=0.9),
            duration,
            sample_rate_hz=RATE,
        )
        return voice.samples[: round(RATE * duration)]

    for length in (14.0, 15.5, 17.0, 18.5):
        glide = synth(length, None)
        for hz in pitches:
            first = synth(length, hz)
            yield Pair("shorter", "a", glide, first, synth(length / 1.10, hz))
            yield Pair("repeat", "a", glide, first, first)
            yield Pair("pitch", "a", glide, first, synth(length, hz * 2 ** (2 / 12)))


def _svd_pairs(sessions: list[str]) -> Iterator[Pair]:
    def read(session: str, task: str) -> np.ndarray:
        name, _ = svd.member_names(session, task)
        samples, rate = csl.read_csl((CORPUS_DIR / "svd-egg-weight" / name).read_bytes())
        return avid.resample(samples / 32768, rate, RATE)

    for session in sessions:
        for vowel in "aiu":
            glide = read(session, f"{vowel}_lhl")
            high = parselmouth.Sound(read(session, f"{vowel}_h"), sampling_frequency=RATE)
            # Praat resynthesizes unvoiced intervals with a random offset. The same
            # session must give the same pair regardless of worker count or trial order.
            seed = int(session) * 1000 + ord(vowel)
            parselmouth.praat.run(f"random_initializeWithSeedUnsafelyButPredictably ({seed})")
            low, raised = (
                parselmouth.praat.call(high, "Change gender", 75, 600, ratio, 0, 1, 1).values[0]
                for ratio in (0.95, 1.05)
            )
            gain = 0.8 / max(abs(low).max(), abs(raised).max())
            yield Pair("edited", vowel, glide, low * gain, raised * gain)


def _blocks(samples: np.ndarray, silence: int = 0) -> np.ndarray:
    padded = np.pad(samples, (silence, silence + (-len(samples) % HOP)))
    return padded.astype("<f4").reshape(-1, HOP)


def _native(glide: np.ndarray, first: np.ndarray, second: np.ndarray) -> dict[str, Any]:
    snapshot = vocal_analyzer_core.ResonanceSnapshotSession(RATE)
    snapshot.start_calibration()
    for block in glide:
        snapshot.accept_samples(block)
    try:
        calibration = json.loads(snapshot.finish_calibration())
    except ValueError as error:
        if str(error) != "insufficient_voiced_frames":
            raise
        return {"error": str(error)}
    live = vocal_analyzer_core.StreamingAnalyzer(json.dumps(CONFIG), clock=lambda: 0.0)
    frames = []
    for i, block in enumerate(chain(first, second)):
        meta = json.dumps({"timestamp_s": i * HOP / RATE})
        (packet,) = json.loads(live.accept_pcm_json(block.tobytes(), meta))
        match = json.loads(snapshot.accept_samples(block))["match"]
        frames.append([packet["frame"], match])
    return {"calibration": calibration, "frames": frames}


def replay_pair(process: subprocess.Popen[str], pair: Pair) -> list[dict[str, Any]]:
    assert process.stdin and process.stdout
    glide = _blocks(pair.glide)
    a, b = (_blocks(x, RATE * 2 // 5) for x in (pair.first, pair.second))
    decisions = []
    for first, second in ((a, b), (b, a)):
        request = {
            "config": CONFIG,
            "hop": HOP,
            "blocks": [
                base64.b64encode(x.tobytes()).decode("ascii") for x in (glide, first, second)
            ],
            "native": _native(glide, first, second),
        }
        process.stdin.write(json.dumps(request) + "\n")
        process.stdin.flush()
        reply = process.stdout.readline()
        if not reply:
            raise RuntimeError("Browser binding replay stopped before returning a decision")
        decisions.append(json.loads(reply))
    return decisions


def score(condition: str, forward: dict[str, Any], reverse: dict[str, Any]) -> str:
    """A pair succeeds only if both presentation orders give the expected result."""
    if condition == "pitch" and forward["reason"] == reverse["reason"] == "pitch":
        return "matched_retry"
    if forward["reason"] or reverse["reason"]:
        return "unavailable"
    up, down = forward["shiftPct"], reverse["shiftPct"]
    if condition == "pitch":
        return "missed_pitch_change"
    if condition == "repeat" or condition.startswith("repeat_"):
        return "repeat_stable" if max(abs(up), abs(down)) <= 3 else "repeat_drift"
    return "correct" if up > 0 > down else "incorrect"


def _experiment(pair: Pair, process: subprocess.Popen[str]) -> dict[str, list[dict[str, Any]]]:
    assert process.stdin and process.stdout
    glide = _blocks(pair.glide)
    a, b = (_blocks(x, RATE * 2 // 5) for x in (pair.first, pair.second))
    program = EXAMPLES / "contrast"
    decisions: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for first, second in ((a, b), (b, a)):
        result = subprocess.run(
            [program, json.dumps(CONFIG), str(len(glide))],
            input=glide.tobytes() + first.tobytes() + second.tobytes(),
            stdout=subprocess.PIPE,
            check=True,
        )
        request = json.loads(result.stdout)
        request["split"] = len(first)
        process.stdin.write(json.dumps(request) + "\n")
        process.stdin.flush()
        for method, decision in json.loads(process.stdout.readline()).items():
            decisions[method].append(decision)
    return decisions


@contextmanager
def comparison_process(*, ablate: bool = False) -> Iterator[subprocess.Popen[str]]:
    script = "contrast-ablation" if ablate else "contrast-replay"
    command = ["node", "--import", "tsx", f"benchmarks/{script}.ts"]
    with subprocess.Popen(
        command, cwd=REPO_ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    ) as process:
        yield process
        assert process.stdin
        process.stdin.close()
        if process.wait():
            raise RuntimeError("Vowel comparison stopped unexpectedly")


def evaluate(pairs: Iterator[Pair], *, ablate: bool = False) -> dict[str, Counter[str]]:
    counts: dict[str, Counter[str]] = defaultdict(Counter)
    with comparison_process(ablate=ablate) as process:
        for pair in pairs:
            trials = (
                _experiment(pair, process) if ablate else {"baseline": replay_pair(process, pair)}
            )
            baseline = score(pair.condition, *trials["baseline"])
            for method, decisions in trials.items():
                name = f"{pair.condition}_{pair.vowel}"
                group = counts[f"{name}/{method}" if ablate else name]
                group["pairs"] += 1
                outcome = score(pair.condition, *decisions)
                group[outcome] += 1
                if outcome != baseline:
                    group[f"{baseline}_to_{outcome}"] += 1
                for decision in decisions:
                    group[decision["reason"] or "reported"] += 1
    return counts


def _partition(
    pitches: tuple[int, ...], sessions: list[str], ablate: bool
) -> dict[str, Counter[str]]:
    return evaluate(chain(_tube_pairs(pitches), _svd_pairs(sessions)), ablate=ablate)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sessions", type=int, default=208, help="Number of public SVD sessions")
    parser.add_argument("--pitches", type=int, default=len(PITCHES), help="Number of tube pitches")
    parser.add_argument("--workers", type=int, default=1, help="Parallel native and browser pairs")
    parser.add_argument("--ablate", action="store_true", help="Compare native snapshot variants")
    args = parser.parse_args()
    _, sessions = contrast_sessions()
    if not 0 <= args.sessions <= len(sessions) or not 0 <= args.pitches <= len(PITCHES):
        parser.error("Counts must be within the available sessions and pitches")
    sessions = sessions[: args.sessions]
    pitches = PITCHES[: args.pitches]
    if not 1 <= args.workers <= max(len(sessions), len(pitches)):
        parser.error("Each worker needs at least one trial")
    counts: dict[str, Counter[str]] = defaultdict(Counter)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        partitions = [
            pool.submit(
                _partition, pitches[i :: args.workers], sessions[i :: args.workers], args.ablate
            )
            for i in range(args.workers)
        ]
        for partition in partitions:
            for name, values in partition.result().items():
                counts[name].update(values)
    report = {
        "svd_sessions_sha256": hashlib.sha256("\n".join(sessions).encode()).hexdigest(),
        "pitches_hz": pitches,
        "counts": counts,
    }
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
