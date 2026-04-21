"""Compare openai-whisper and faster-whisper on the same audio corpus.

Runs each backend at each requested model size on each provided
fixture, measures wall-time (median + p95 over N runs), transcript
divergence (word-level edit distance), and word-timestamp drift on
aligned word pairs. Writes ``spikes/whisper_results.json`` and a
human-readable ``spikes/whisper_summary.md``.

Invocation::

    uv run python -m spikes.whisper_eval \\
        --fixture benchmarks/perf/fixtures/sample-recording.wav \\
        --fixture short-smoke.wav \\
        --models tiny base \\
        --runs 2

Both extras must be installed first::

    uv sync --extra transcribe --extra transcribe-faster
"""

from __future__ import annotations

import argparse
import statistics
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "src"))
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from benchmarks.reporting import (  # noqa: E402
    environment_metadata,
    git_metadata,
    now_utc,
    write_json,
)
from vocal_analyzer.engine.transcription import (  # noqa: E402
    SUPPORTED_BACKENDS,
    SUPPORTED_MODELS,
    transcribe_audio,
)
from vocal_analyzer.models.transcription import TranscriptResult  # noqa: E402


@dataclass
class RunTiming:
    backend: str
    model: str
    fixture: str
    wall_seconds: list[float]
    median_seconds: float
    p95_seconds: float
    word_count: int
    full_text: str
    word_timings: list[tuple[str, float, float]]


@dataclass
class ComparisonRow:
    fixture: str
    model: str
    openai_median_s: float
    faster_median_s: float
    speedup: float  # openai / faster; >1 = faster-whisper is faster
    openai_word_count: int
    faster_word_count: int
    word_error_rate: float  # faster-whisper hypothesis vs openai-whisper reference
    word_alignment_count: int
    median_abs_start_drift_ms: float | None
    median_abs_end_drift_ms: float | None


def _word_edit_distance(ref: list[str], hyp: list[str]) -> int:
    """Classical Levenshtein distance on word tokens."""
    n, m = len(ref), len(hyp)
    if n == 0:
        return m
    if m == 0:
        return n
    prev = list(range(m + 1))
    for i in range(1, n + 1):
        curr = [i] + [0] * m
        for j in range(1, m + 1):
            cost = 0 if ref[i - 1] == hyp[j - 1] else 1
            curr[j] = min(
                curr[j - 1] + 1,
                prev[j] + 1,
                prev[j - 1] + cost,
            )
        prev = curr
    return prev[m]


def _normalize_word(w: str) -> str:
    return "".join(c.lower() for c in w if c.isalnum())


def _word_error_rate(ref_words: list[str], hyp_words: list[str]) -> float:
    ref = [w for w in (_normalize_word(w) for w in ref_words) if w]
    hyp = [w for w in (_normalize_word(w) for w in hyp_words) if w]
    if not ref:
        return 0.0 if not hyp else 1.0
    return _word_edit_distance(ref, hyp) / len(ref)


def _timing_drift_ms(
    ref: list[tuple[str, float, float]],
    hyp: list[tuple[str, float, float]],
) -> tuple[int, float | None, float | None]:
    """Align words positionally where normalized text matches, return drifts in ms."""
    start_drifts: list[float] = []
    end_drifts: list[float] = []
    i = j = 0
    while i < len(ref) and j < len(hyp):
        ref_text = _normalize_word(ref[i][0])
        hyp_text = _normalize_word(hyp[j][0])
        if ref_text == hyp_text and ref_text:
            start_drifts.append(abs(ref[i][1] - hyp[j][1]) * 1000)
            end_drifts.append(abs(ref[i][2] - hyp[j][2]) * 1000)
            i += 1
            j += 1
            continue
        # mismatch: greedy skip on whichever side has a shorter word
        if len(ref_text) <= len(hyp_text):
            i += 1
        else:
            j += 1
    count = len(start_drifts)
    if count == 0:
        return 0, None, None
    return count, statistics.median(start_drifts), statistics.median(end_drifts)


def _run_once(backend: str, model: str, audio_path: Path) -> tuple[float, TranscriptResult]:
    start = time.perf_counter()
    result = transcribe_audio(audio_path, model_name=model, backend=backend)
    return time.perf_counter() - start, result


def _measure_backend(
    backend: str,
    model: str,
    audio_path: Path,
    runs: int,
) -> RunTiming:
    wall: list[float] = []
    last_result: TranscriptResult | None = None
    for _ in range(runs):
        elapsed, result = _run_once(backend, model, audio_path)
        wall.append(elapsed)
        last_result = result
    assert last_result is not None
    sorted_wall = sorted(wall)
    p95_idx = max(0, int(round(0.95 * (len(sorted_wall) - 1))))
    return RunTiming(
        backend=backend,
        model=model,
        fixture=str(audio_path),
        wall_seconds=wall,
        median_seconds=statistics.median(wall),
        p95_seconds=sorted_wall[p95_idx],
        word_count=len(last_result.segments),
        full_text=last_result.full_text,
        word_timings=[(s.text, s.start, s.end) for s in last_result.segments],
    )


def _compare(openai: RunTiming, faster: RunTiming) -> ComparisonRow:
    openai_words = [t[0] for t in openai.word_timings]
    faster_words = [t[0] for t in faster.word_timings]
    wer = _word_error_rate(openai_words, faster_words)
    count, start_ms, end_ms = _timing_drift_ms(openai.word_timings, faster.word_timings)
    return ComparisonRow(
        fixture=openai.fixture,
        model=openai.model,
        openai_median_s=openai.median_seconds,
        faster_median_s=faster.median_seconds,
        speedup=(openai.median_seconds / faster.median_seconds) if faster.median_seconds else 0.0,
        openai_word_count=len(openai_words),
        faster_word_count=len(faster_words),
        word_error_rate=wer,
        word_alignment_count=count,
        median_abs_start_drift_ms=start_ms,
        median_abs_end_drift_ms=end_ms,
    )


def _format_markdown(
    timings: list[RunTiming],
    comparisons: list[ComparisonRow],
    metadata: dict,
) -> str:
    lines = [
        "# faster-whisper vs openai-whisper evaluation",
        "",
        f"Run at {metadata['generated_at']} on `{metadata['environment']['platform']}`.",
        f"Git: `{metadata['git']['branch']}` @ `{metadata['git']['short_sha']}`"
        + (" (dirty)" if metadata['git']['dirty'] else ""),
        "",
        "## Timing & divergence (median over runs)",
        "",
        "| fixture | model | openai (s) | faster (s) | speedup | WER | Δstart ms | Δend ms |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for c in comparisons:
        start_ms = f"{c.median_abs_start_drift_ms:.1f}" if c.median_abs_start_drift_ms else "n/a"
        end_ms = f"{c.median_abs_end_drift_ms:.1f}" if c.median_abs_end_drift_ms else "n/a"
        lines.append(
            f"| `{Path(c.fixture).name}` | {c.model} | "
            f"{c.openai_median_s:.2f} | {c.faster_median_s:.2f} | "
            f"{c.speedup:.2f}× | {c.word_error_rate:.3f} | {start_ms} | {end_ms} |"
        )
    lines += [
        "",
        "## Word counts (transcript length sanity check)",
        "",
        "| fixture | model | openai words | faster words |",
        "| --- | --- | ---: | ---: |",
    ]
    for c in comparisons:
        lines.append(
            f"| `{Path(c.fixture).name}` | {c.model} | "
            f"{c.openai_word_count} | {c.faster_word_count} |"
        )
    lines += [
        "",
        "## Recommendation",
        "",
        "_To be filled in by hand based on the numbers above and the image-size delta "
        "captured separately via `docker compose build`._",
        "",
    ]
    return "\n".join(lines) + "\n"


def run_evaluation(
    fixtures: list[Path],
    models: list[str],
    runs: int,
    output_dir: Path,
) -> None:
    timings: list[RunTiming] = []
    comparisons: list[ComparisonRow] = []

    for fixture in fixtures:
        if not fixture.exists():
            raise FileNotFoundError(f"Fixture not found: {fixture}")
        for model in models:
            print(f"  [{fixture.name} @ {model}] measuring openai-whisper…", flush=True)
            openai_timing = _measure_backend("openai-whisper", model, fixture, runs)
            timings.append(openai_timing)
            print(f"    median {openai_timing.median_seconds:.2f}s over {runs} runs", flush=True)

            print(f"  [{fixture.name} @ {model}] measuring faster-whisper…", flush=True)
            faster_timing = _measure_backend("faster-whisper", model, fixture, runs)
            timings.append(faster_timing)
            print(f"    median {faster_timing.median_seconds:.2f}s over {runs} runs", flush=True)

            comparisons.append(_compare(openai_timing, faster_timing))

    metadata = {
        "generated_at": now_utc().isoformat(),
        "git": git_metadata(),
        "environment": environment_metadata(),
        "models": models,
        "runs_per_cell": runs,
        "fixtures": [str(f) for f in fixtures],
        "backends": list(SUPPORTED_BACKENDS),
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "metadata": metadata,
        "timings": [asdict(t) for t in timings],
        "comparisons": [asdict(c) for c in comparisons],
    }
    write_json(output_dir / "whisper_results.json", payload)
    (output_dir / "whisper_summary.md").write_text(
        _format_markdown(timings, comparisons, metadata)
    )
    print(f"\nResults written to {output_dir}/")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Compare openai-whisper vs faster-whisper on provided fixtures.",
    )
    parser.add_argument(
        "--fixture",
        type=Path,
        action="append",
        required=True,
        help="Audio fixture to transcribe. Repeatable.",
    )
    parser.add_argument(
        "--models",
        nargs="+",
        choices=SUPPORTED_MODELS,
        default=["tiny", "base"],
        help="Whisper model sizes to evaluate (default: tiny base).",
    )
    parser.add_argument(
        "--runs",
        type=int,
        default=2,
        help="Warm runs per (fixture, model, backend) cell (default: 2).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=_REPO_ROOT / "spikes",
    )
    args = parser.parse_args()

    if args.runs < 1:
        raise SystemExit("--runs must be >= 1")

    try:
        run_evaluation(args.fixture, args.models, args.runs, args.output_dir)
    except (FileNotFoundError, RuntimeError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
