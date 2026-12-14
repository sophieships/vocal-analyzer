"""Replay the same synthetic packets in native Rust and paced browser workers."""

from __future__ import annotations

import base64
import hashlib
import json
import platform
import subprocess
import sys
from collections import Counter, defaultdict
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from itertools import islice
from pathlib import Path
from typing import Any

import numpy as np

from benchmarks import contrast_replay as cr
from benchmarks.contrast_controls import _shorten_front, control_pairs
from benchmarks.paired_vowel_challenge import hold
from benchmarks.paired_vowels import confirmation, score_pair, session
from benchmarks.tube.corpus import QUALITIES, _source
from benchmarks.tube.render import render
from benchmarks.tube.shapes import SHAPES, tract

ENGINES = ("chromium", "firefox", "webkit")
Pair = tuple[str, bool, np.ndarray, np.ndarray]


def sustained(cm: float, key: str) -> np.ndarray:
    tube = tract(SHAPES["a"], cm)
    voice = render(
        lambda _: tube,
        lambda _: 200.0,
        _source(key, QUALITIES["modal"]),
        30,
        sample_rate_hz=cr.RATE,
    )
    return voice.samples[: 30 * cr.RATE]


def inputs() -> Iterator[Pair]:
    pitches = (140, 320)
    uniform = list(islice(cr._tube_pairs(pitches), 6))
    for i, pair in enumerate(uniform):
        yield (
            f"{pair.condition}_{pitches[i // 3]}",
            pair.condition == "shorter",
            pair.first,
            pair.second,
        )

    seen = set()
    for pair in control_pairs(pitches):
        name = f"{pair.condition}_{pair.vowel}"
        if name not in seen and pair.condition in {
            "asymmetric_140hz",
            "repeat_timed_140hz",
            "asymmetric_breathy_320hz",
            "repeat_breathy_320hz",
        }:
            seen.add(name)
            yield name, name.startswith("asymmetric"), pair.first, pair.second

    pair = uniform[0]
    yield "partial", True, pair.first[:-37], pair.second[:-513]
    tube = tract(SHAPES["u"], 15.5)
    for seed in range(3):
        key = f"oo-followup-320-0-{seed}"
        a, _ = hold(tube, _source(key + "-a", QUALITIES["modal"]), 320, 0, 0, "same")
        for label, target in (("unchanged", tube), ("front", _shorten_front(tube))):
            b, _ = hold(target, _source(key + "-b", QUALITIES["breathy"]), 320, 0.6, 1, "alternate")
            yield f"oo_{label}_{seed}", label == "front", a, b

    a = sustained(17.0, "duration-a")
    b = sustained(17.0 / 1.1, "duration-b")

    def pause(x: np.ndarray) -> np.ndarray:
        return np.pad(x[: cr.RATE // 2], (0, 5 * cr.RATE // 2))

    yield "silence_one", True, a[: 3 * cr.RATE], pause(b)
    yield "silence_both", True, pause(a), pause(b)
    yield "unequal", True, a[: 20 * cr.RATE], b
    yield "maximum", True, a, b


def encode(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def measure(wasm: bytes, pairs: list[Pair]) -> dict[str, Any]:
    payload = json.dumps(
        {
            "rate": cr.RATE,
            "wasm": encode(wasm),
            "audio": [[encode(x.tobytes()) for x in (a, b)] for _, _, a, b in pairs],
        }
    ).encode()

    def run(engine: str) -> dict[str, Any]:
        result = subprocess.check_output(
            ["node", str(Path(__file__).with_name("paired-worker.mjs")), engine],
            input=payload,
            timeout=600,
        )
        return json.loads(result)

    with ThreadPoolExecutor(max_workers=len(ENGINES)) as pool:
        return dict(zip(ENGINES, pool.map(run, ENGINES), strict=True))


def stats(values: list[float]) -> dict[str, float | int]:
    return {
        "n": len(values),
        "p50": round(float(np.median(values)), 3),
        "p95": round(float(np.percentile(values, 95)), 3),
        "max": round(max(values), 3),
    }


def latency(values: list[float]) -> dict[str, float | int]:
    return {**stats(values), "over_20ms": sum(v > 20 for v in values)}


def native_readings(pairs: list[Pair]) -> list[list[dict[str, Any]]]:
    expected = []
    with session(cr.RATE, 9) as replay:
        for name, _, a, b in pairs:
            deadlines = list(range(600, min(len(a), len(b)) * 1000 // cr.RATE + 1, 100))
            for first, second in ((a, b), (b, a)):
                trial = replay(first, second)
                updates = trial["updates"]
                if [r["ms"] for r in updates] != deadlines:
                    raise ValueError(f"Wrong deadline sequence for {name}")
                if name.startswith("silence") and any(
                    r["fresh"] for r in updates if r["ms"] >= 700
                ):
                    raise ValueError("A silent tail supplied fresh evidence")
                for row in updates:
                    del row["delay_us"]
                expected.append([*updates, trial["final"]])
    return expected


def delivered(trial: dict[str, Any], expected: list[dict[str, Any]]) -> dict[str, Any]:
    updates = [json.loads(row["reading"]) for row in trial["updates"]]
    final = json.loads(trial["flush"][1]["reading"])
    # Compare the original Rust JSON values before adding page timings. Keep signed zero.
    if json.dumps([*updates, final], sort_keys=True) != json.dumps(expected, sort_keys=True):
        raise ValueError("Worker readings differ from native Rust")
    for row, measured in zip(updates, trial["updates"], strict=True):
        row["delay_us"] = measured["latency"] * 1000
    return {"updates": updates, "final": final}


def summarize(
    data: dict[str, Any], pairs: list[Pair], expected: list[list[dict[str, Any]]]
) -> dict[str, Any]:
    trials = data["trials"]
    if len(trials) != len(expected):
        raise ValueError("Wrong number of worker trials")
    packets = [packet for trial in trials for packet in trial["packets"]]
    updates = [row for trial in trials for row in trial["updates"]]
    scores: dict[str, dict[str, Counter[str]]] = defaultdict(lambda: defaultdict(Counter))
    arrivals = []
    late_updates = []
    for i, (name, changed, a, b) in enumerate(pairs):
        readings = []
        packet_count = sum((len(x) + cr.HOP - 1) // cr.HOP for x in (a, b))
        for j in (2 * i, 2 * i + 1):
            trial = trials[j]
            if len(trial["packets"]) != packet_count:
                raise ValueError(f"Packet count mismatch for {name}")
            reading = delivered(trial, expected[j])
            for row in reading["updates"]:
                if row["delay_us"] > 20_000:
                    late_updates.append(
                        {
                            "pair": name,
                            "order": "reverse" if j % 2 else "forward",
                            "ms": row["ms"],
                            "latency_ms": row["delay_us"] / 1000,
                        }
                    )
            live = confirmation(reading["updates"])
            if live:
                arrivals.append(live["ms"] + live["delay_us"] / 1000)
            readings.append(reading)
        score_pair(scores[name], *readings, changed=changed)
    return {
        "version": data["version"],
        "orders": len(trials),
        "init_ms": data["initial"]["latency"],
        "packet_ms": {
            field: latency([p[field] for p in packets])
            for field in ("backlog", "compute", "roundTrip", "latency")
        },
        "update_ms": latency([r["latency"] for r in updates]),
        "late_updates": late_updates,
        "first_update_ms": latency([t["updates"][0]["latency"] for t in trials]),
        "confirmed_from_b_start_ms": stats(arrivals) if arrivals else None,
        "finish_a_ms": latency([t["flush"][0]["latency"] for t in trials]),
        "finish_b_ms": latency([t["flush"][1]["latency"] for t in trials]),
        "tree_rss_kib": {
            "initial": data["initialRss"],
            "peak": data["peakRss"],
            "playback_peak": data["playbackRss"],
            "samples": data["samples"],
        },
        "wasm_bytes": {
            "linear_initial": data["initial"]["linear"],
            "linear_peak": data["released"]["linear"],
            "live_peak_between_calls": data["peak"],
            "live_after_reset": data["released"]["live"],
        },
        "scores": scores,
    }


def main() -> None:
    wasm = Path(sys.argv[1]).read_bytes()
    pairs = [(name, changed, a.astype("<f4"), b.astype("<f4")) for name, changed, a, b in inputs()]
    expected = native_readings(pairs)
    workers = measure(wasm, pairs)
    report = {
        "os": platform.system(),
        "architecture": platform.machine(),
        "standalone_wasm_sha256": hashlib.sha256(wasm).hexdigest(),
        "pairs": len(pairs),
        "readings_per_engine": sum(map(len, expected)),
        "workers": {key: summarize(value, pairs, expected) for key, value in workers.items()},
    }
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
