"""Replay every take through every room and the live analyzer, and score what it shows.

``uv run python -m benchmarks.live_pitch_rooms.run --half tune``. Each take reaches the
analyzer in 20 ms packets at 48 kHz with the settings Practice sends for pitch.
"""

from __future__ import annotations

import argparse
import json
import zlib
from concurrent.futures import ProcessPoolExecutor
from functools import cache
from pathlib import Path

import numpy as np

from benchmarks.live_pitch_rooms.rooms import ROOMS
from benchmarks.live_pitch_rooms.voices import (
    CLIPS,
    GRID_S,
    KINDS,
    RATE,
    TAKES_PER_KIND,
    Take,
    takes,
)

PACKET_S = 0.020
LOW_VOICE_HZ = 120.0
CONFIG = json.dumps(
    {
        "schema_version": "realtime-config-v1",
        "sample_rate_hz": RATE,
        "enabled_metrics": ["levels", "pitch", "rolling_pitch"],
    }
)
_takes = cache(takes)


def replay(audio: np.ndarray) -> np.ndarray:
    """One row per packet: arrival time, pitch time, pitch or NaN, ambiguous, milliseconds."""
    import vocal_analyzer_core

    core = vocal_analyzer_core.StreamingAnalyzer(CONFIG)
    hop = round(PACKET_S * RATE)
    rows = []
    for start in range(0, len(audio) - hop + 1, hop):
        for p in json.loads(
            core.accept_samples(
                audio[start : start + hop], sample_rate_hz=RATE, timestamp_s=start / RATE
            )
        ):
            frame = p["frame"]
            shown = frame["voiced"] and "warming_up" not in frame["reasons"]
            rows.append(
                (
                    p["timestamp_s"] + PACKET_S,
                    frame["timestamp_s"],
                    frame["f0_hz"] if shown else np.nan,
                    "pitch_ambiguous" in frame["reasons"],
                    p["status"]["analysis_latency_ms"],
                )
            )
    return np.array(rows, dtype=float)


def score(take: Take, rows: np.ndarray, start_s: float = 0.0) -> dict[str, list[float]]:
    """Counts for one replay, so that conditions can pool takes of different lengths."""
    arrival, centre, shown, ambiguous, cost = rows.T
    index = np.round((centre + start_s) / GRID_S).astype(int)
    keep = (centre > 0) & (index < len(take.truth_hz))
    keep &= np.concatenate([[True], np.diff(centre) > 0])
    truth, absent = take.truth_hz[index[keep]], take.absent[index[keep]]
    # Echo rings on after a voice stops, so silence is scored 0.3 s after each phrase.
    at = centre[keep] + start_s
    for _, end in take.phrases:
        absent &= ~((at > end) & (at < end + 0.3))
    hz, flagged = shown[keep], ambiguous[keep] > 0
    both = np.isfinite(truth) & np.isfinite(hz)
    ratio = hz[both] / truth[both]
    octave = ((ratio > 1.8) & (ratio < 2.2)) | ((ratio > 0.45) & (ratio < 0.55))
    gross = np.abs(ratio - 1) > 0.2
    low = truth < LOW_VOICE_HZ
    wrong = np.zeros(len(truth), bool)
    wrong[both] = gross
    out = {
        "octave": [octave.sum(), both.sum()],
        "gross": [(gross & ~octave).sum(), both.sum()],
        "off": [((np.abs(np.log2(ratio)) > 1 / 24) & ~gross).sum(), both.sum()],
        "missed": [(np.isfinite(truth) & np.isnan(hz)).sum(), np.isfinite(truth).sum()],
        "false": [(absent & np.isfinite(hz)).sum(), absent.sum()],
        "flagged": [(both & flagged).sum(), both.sum()],
        "low_wrong": [(wrong & low).sum(), (both & low).sum()],
        "low_missed": [(low & np.isnan(hz)).sum(), low.sum()],
        "cost_ms": list(cost),
        "start_ms": [],
        "stop_ms": [],
    }
    clock = arrival + start_s
    for begin, end in take.phrases:
        if begin < start_s:
            continue
        near = np.interp(begin + 0.03, np.arange(len(take.truth_hz)) * GRID_S, take.truth_hz)
        right = np.isfinite(shown) & (np.abs(np.log2(shown / near)) < 1 / 3)
        first = clock[right & (centre + start_s >= begin - 0.03) & (clock < end + 0.3)]
        out["start_ms"].append(1000 * (first[0] - begin) if len(first) else np.inf)
        # The first packet without a pitch once the phrase is over.
        after = clock >= end
        dark = clock[after & np.isnan(shown) & (centre + start_s >= end - 0.05)]
        out["stop_ms"].append(1000 * (dark[0] - end) if len(dark) else np.inf)
    return {key: [float(v) for v in value] for key, value in out.items()}


def _job(job: tuple[str, int, str]) -> tuple[str, str, dict[str, list[float]]]:
    half, number, name = job
    take, room = _takes(half)[number], ROOMS[name]
    rng = np.random.default_rng([zlib.crc32(name.encode()), zlib.crc32(take.name.encode())])
    audio = room.apply(take.audio, rng, half)
    start_s = 0.0
    if room.skip_lead:
        start_s = float(np.flatnonzero(np.isfinite(take.truth_hz))[0]) * GRID_S + 0.05
        audio = audio[int(start_s * RATE) :]
    return name, take.kind, score(take, replay(audio), start_s)


def pool(parts: list[dict[str, list[float]]]) -> dict[str, float]:
    out = {}
    for key in ("octave", "gross", "off", "missed", "false", "flagged", "low_wrong", "low_missed"):
        hit, of = np.sum([p[key] for p in parts], axis=0)
        out[key] = round(100 * hit / of, 2) if of else float("nan")
    for key, quantiles in (("start_ms", (50, 90)), ("stop_ms", (50, 90)), ("cost_ms", (50, 95))):
        values = np.concatenate([p[key] for p in parts])
        for q in quantiles:
            value = np.percentile(values, q, method="nearest") if len(values) else np.nan
            out[f"{key[:-3]}_p{q}"] = round(float(value), 2)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--half", choices=("tune", "check"), required=True)
    parser.add_argument("--room", action="append", choices=tuple(ROOMS), help="default: all")
    parser.add_argument("--json", type=Path, help="also write every pooled number here")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    names = args.room or list(ROOMS)
    count = len(KINDS) * TAKES_PER_KIND + len(CLIPS[args.half])
    jobs = [(args.half, i, name) for name in names for i in range(count)]
    with ProcessPoolExecutor(args.workers) as workers:
        results = list(workers.map(_job, jobs, chunksize=8))
    table = {name: pool([r for n, _, r in results if n == name]) for name in names}
    kinds = sorted({kind for _, kind, _ in results})
    by_kind = {
        name: {kind: pool([r for n, k, r in results if (n, k) == (name, kind)]) for kind in kinds}
        for name in names
    }
    head = (
        "octave",
        "gross",
        "off",
        "missed",
        "false",
        "low_wrong",
        "low_missed",
        "start_p50",
        "start_p90",
        "stop_p50",
        "stop_p90",
    )
    print("| Room | " + " | ".join(head) + " |\n|" + " --- |" * (len(head) + 1))
    for name, row in table.items():
        print(f"| {name} | " + " | ".join(f"{row[key]:g}" for key in head) + " |")
    costs = np.concatenate([r["cost_ms"] for _, _, r in results])
    print(f"\nPacket cost: median {np.median(costs):.2f} ms, p95 {np.percentile(costs, 95):.2f} ms")
    if args.json:
        args.json.write_text(json.dumps({"rooms": table, "kinds": by_kind}, indent=1) + "\n")


if __name__ == "__main__":
    main()
