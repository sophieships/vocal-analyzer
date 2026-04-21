"""Probe faster-whisper configuration knobs to see if macOS slowness is a config issue.

Varies compute_type, beam_size, and cpu_threads on a shared fixture.
Writes nothing to disk — prints a table for human reading.

Not meant to be committed long-term; this is a one-off investigation
tool accompanying the #122 spike.
"""

from __future__ import annotations

import argparse
import statistics
import sys
import time
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "src"))


def _time_runs(fn, runs: int) -> tuple[float, float, int]:
    """Return (median_wall, best_wall, last_word_count)."""
    walls: list[float] = []
    words = 0
    for _ in range(runs):
        t = time.perf_counter()
        words = fn()
        walls.append(time.perf_counter() - t)
    return statistics.median(walls), min(walls), words


def _openai_baseline(audio: Path, model: str) -> int:
    import whisper

    m = whisper.load_model(model)
    r = m.transcribe(str(audio), word_timestamps=True)
    return sum(len(s.get("words", [])) for s in r.get("segments", []))


def _faster_run(
    audio: Path,
    model: str,
    compute_type: str,
    beam_size: int,
    cpu_threads: int,
) -> int:
    import faster_whisper

    m = faster_whisper.WhisperModel(
        model,
        device="cpu",
        compute_type=compute_type,
        cpu_threads=cpu_threads,
    )
    segments_iter, _ = m.transcribe(
        str(audio), word_timestamps=True, beam_size=beam_size
    )
    words = 0
    for seg in segments_iter:
        words += len(seg.words or [])
    return words


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fixture", type=Path, required=True)
    parser.add_argument("--model", default="base")
    parser.add_argument("--runs", type=int, default=2)
    args = parser.parse_args()

    if not args.fixture.exists():
        raise SystemExit(f"missing fixture: {args.fixture}")

    print(f"fixture: {args.fixture.name}  model: {args.model}  runs/cell: {args.runs}")
    print()

    print("== openai-whisper baseline ==")
    median, best, words = _time_runs(
        lambda: _openai_baseline(args.fixture, args.model), args.runs
    )
    print(f"  openai-whisper {args.model:6s}   median={median:6.2f}s  best={best:6.2f}s  words={words}")
    print()

    configs = [
        # (compute_type, beam_size, cpu_threads, label)
        ("int8", 5, 0, "int8          beam=5 threads=auto (current default)"),
        ("int8", 1, 0, "int8          beam=1 threads=auto"),
        ("int8", 5, 8, "int8          beam=5 threads=8 (P-cores)"),
        ("int8_float32", 5, 0, "int8_float32  beam=5 threads=auto"),
        ("int8_float32", 1, 0, "int8_float32  beam=1 threads=auto"),
        ("float32", 5, 0, "float32       beam=5 threads=auto"),
        ("float32", 1, 0, "float32       beam=1 threads=auto"),
    ]

    print("== faster-whisper sweeps ==")
    for compute_type, beam_size, cpu_threads, label in configs:
        try:
            median, best, words = _time_runs(
                lambda ct=compute_type, bs=beam_size, th=cpu_threads: _faster_run(
                    args.fixture, args.model, ct, bs, th
                ),
                args.runs,
            )
            print(
                f"  {label:50s}  median={median:6.2f}s  best={best:6.2f}s  words={words}"
            )
        except Exception as exc:
            print(f"  {label:50s}  FAILED: {exc}")


if __name__ == "__main__":
    main()
