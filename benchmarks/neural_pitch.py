"""Evaluate the SwiftF0 neural pitch tracker beside the shipped Praat pitch track (#1279).

Two references, both scored with the PTDB-TUG REF frame metrics
(``benchmarks.validation.pitch_frame_metrics.pitch_reference_metrics``):

- PTDB-TUG: the 24 gold-standard rows and their laryngograph REF tracks.
- Labelled takes: local recordings labelled by wide fixed-range (60-600 Hz) Praat AC and CC
  agreement. Frames where AC and CC disagree, or where only one is voiced, are ambiguous and
  excluded from every metric. Adaptive-bounds Praat is the baseline here, never the label.

Every recording goes through the analysis pipeline's input path (``load_audio`` then the 16 kHz
``preprocess_audio``), and the baseline is ``extract_pitch_frame_track`` with its shipped adaptive
bounds at a 10 ms step. The candidate's 16 ms frames are sampled onto the reference grid by
nearest frame centre, so every method is scored on the same frames. ``hybrid`` keeps the
baseline's voicing and lets SwiftF0 choose each voiced frame's octave (``benchmarks.pitch_hybrid``).

The candidate needs the benchmark-only dependency group:
``uv run --extra neural --group pitch-bench python -m benchmarks.neural_pitch --help``.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import platform
import statistics
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path
from typing import Any, TypeVar

import numpy as np
import parselmouth

from benchmarks import download
from benchmarks.manifest_gold_standard import GOLD_STANDARD_MANIFEST
from benchmarks.paths import ARTIFACTS_DIR
from benchmarks.pitch_hybrid import NEAREST_OCTAVE, HybridRule, hybrid_octave_hz
from benchmarks.reporting import git_metadata, timestamp_slug, write_json
from benchmarks.validation import pitch_frame_metrics, ptdb_tug
from vocal_analyzer.engine.audio import load_audio, preprocess_audio
from vocal_analyzer.engine.pitch import extract_pitch_frame_track

SWIFT_F0_VERSION = "0.3.0"
# model.onnx inside the swift-f0 0.3.0 wheel (MIT, Lars Nieradzik; the licence ships in the
# wheel's dist-info). uv.lock pins the wheel by hash; this pins the model the wheel carries.
SWIFT_F0_MODEL_SHA256 = "6385e8c2ebc3872e82c9ff5946228de44cd3be77a750ea53698b7dbfe94b0a22"
SWIFT_F0_VOICED_CONFIDENCE = 0.5
GRID_STEP_S = ptdb_tug.REFERENCE_TIME_STEP_S
WIDE_FLOOR_HZ = 60.0
WIDE_CEILING_HZ = 600.0
# AC and CC agree when they read within this many cents of each other; an octave split is 1200.
DEFAULT_AGREEMENT_CENTS = 50.0
# candidate_ungated keeps the candidate's pitch on every frame whatever its confidence, so its
# pitch can be scored on frames its voicing gate drops; its voicing columns carry no meaning.
METHODS = ("baseline", "candidate", "candidate_ungated", "hybrid")
TIMED_METHODS = ("baseline", "candidate")

T = TypeVar("T")


@dataclass(frozen=True)
class Track:
    """Frame-centre times and F0 values; 0 marks an unvoiced frame."""

    times_s: np.ndarray
    hz: np.ndarray


@dataclass(frozen=True)
class Segment:
    """A named time window of one take whose frames the report lists."""

    take_id: str
    label: str
    start_s: float
    end_s: float


def verify_model_file(path: Path, expected_sha256: str) -> None:
    """Refuse a model file whose SHA-256 differs from the pinned one."""
    actual = hashlib.sha256(path.read_bytes()).hexdigest()
    if actual != expected_sha256:
        raise RuntimeError(
            f"SwiftF0 model at {path} has sha256 {actual}; expected {expected_sha256}"
        )


def load_candidate(threads: int | None) -> Any:
    """Return a SwiftF0 detector after checking the installed version and model hash."""
    try:
        import swift_f0
    except ImportError as exc:
        raise SystemExit(
            "swift-f0 is not installed; run with "
            "`uv run --extra neural --group pitch-bench python -m benchmarks.neural_pitch`"
        ) from exc
    installed = metadata.version("swift-f0")
    if installed != SWIFT_F0_VERSION:
        raise SystemExit(f"swift-f0 {installed} is installed; this harness pins {SWIFT_F0_VERSION}")
    verify_model_file(Path(swift_f0.__file__).with_name("model.onnx"), SWIFT_F0_MODEL_SHA256)
    return swift_f0.SwiftF0(threads=threads)


def nearest_frame_values(source: Track, target_times_s: np.ndarray) -> np.ndarray:
    """Sample a track at target times by nearest frame centre.

    A target further than half a source hop from every source frame reads unvoiced (0).
    """
    if source.times_s.size < 2:
        raise ValueError("nearest_frame_values needs a source track of at least two frames")
    hop = float(np.median(np.diff(source.times_s)))
    index = np.clip(np.searchsorted(source.times_s, target_times_s), 1, source.times_s.size - 1)
    left = index - 1
    take_left = np.abs(target_times_s - source.times_s[left]) <= np.abs(
        source.times_s[index] - target_times_s
    )
    nearest = np.where(take_left, left, index)
    values = np.nan_to_num(source.hz[nearest], nan=0.0)
    distance = np.abs(source.times_s[nearest] - target_times_s)
    return np.where(distance <= hop / 2 + 1e-9, values, 0.0)


def agreement_labels(
    ac_hz: np.ndarray,
    cc_hz: np.ndarray,
    tolerance_cents: float = DEFAULT_AGREEMENT_CENTS,
) -> np.ndarray:
    """Combine AC and CC frames into labels: agreed F0, 0 for both unvoiced, NaN for ambiguous.

    The agreed value is the AC reading.
    """
    ac = np.nan_to_num(np.asarray(ac_hz, dtype=float), nan=0.0)
    cc = np.nan_to_num(np.asarray(cc_hz, dtype=float), nan=0.0)
    ac_voiced = ac > 0.0
    cc_voiced = cc > 0.0
    both = ac_voiced & cc_voiced
    cents = np.zeros_like(ac)
    cents[both] = np.abs(1200.0 * np.log2(ac[both] / cc[both]))
    labels = np.full(ac.shape, np.nan)
    labels[~ac_voiced & ~cc_voiced] = 0.0
    agreed = both & (cents <= tolerance_cents)
    labels[agreed] = ac[agreed]
    return labels


def _praat_track(pitch: parselmouth.Pitch) -> Track:
    return Track(pitch.xs(), np.nan_to_num(pitch.selected_array["frequency"], nan=0.0))


def wide_reference_labels(
    sound: parselmouth.Sound,
    tolerance_cents: float = DEFAULT_AGREEMENT_CENTS,
) -> Track:
    """Label a sound by wide fixed-range Praat AC and CC agreement on a 10 ms grid."""
    settings = {
        "time_step": GRID_STEP_S,
        "pitch_floor": WIDE_FLOOR_HZ,
        "pitch_ceiling": WIDE_CEILING_HZ,
        "very_accurate": True,
    }
    ac = _praat_track(sound.to_pitch_ac(**settings))
    cc = _praat_track(sound.to_pitch_cc(**settings))
    return Track(
        ac.times_s, agreement_labels(ac.hz, nearest_frame_values(cc, ac.times_s), tolerance_cents)
    )


def labelled_frame_metrics(labels: np.ndarray, estimated: np.ndarray) -> dict[str, float | int]:
    """Score an estimate against labels on the labelled (non-NaN) frames only."""
    keep = np.isfinite(labels)
    metrics = pitch_frame_metrics.pitch_reference_metrics(list(labels[keep]), estimated[keep])
    metrics["ambiguous_frames"] = int((~keep).sum())
    return metrics


def _timed(function: Callable[[], T], runs: int) -> tuple[T, list[float]]:
    seconds: list[float] = []
    for _ in range(runs):
        started = time.perf_counter()
        value = function()
        seconds.append(time.perf_counter() - started)
    return value, seconds


def _method_tracks(
    sound: parselmouth.Sound,
    detector: Any,
    runs: int,
    rule: HybridRule,
) -> tuple[dict[str, Track], dict[str, list[float]], dict[str, float]]:
    bounds: dict[str, float] = {}

    def baseline() -> Track:
        track = extract_pitch_frame_track(sound, time_step=GRID_STEP_S)
        bounds.update(floor_hz=track.effective_floor_hz, ceiling_hz=track.effective_ceiling_hz)
        return Track(track.times_s, np.nan_to_num(track.frequencies_hz, nan=0.0))

    def candidate() -> Any:
        return detector.detect(sound.values[0].astype(np.float32), int(sound.sampling_frequency))

    timings: dict[str, list[float]] = {}
    baseline_track, timings["baseline"] = _timed(baseline, runs)
    result, timings["candidate"] = _timed(candidate, runs)
    times = result.timestamps + sound.xmin
    voiced = result.confidence >= SWIFT_F0_VOICED_CONFIDENCE
    ungated = Track(times, np.asarray(result.pitch_hz, dtype=float))
    grid = baseline_track.times_s
    hybrid = hybrid_octave_hz(
        baseline_track.hz,
        nearest_frame_values(ungated, grid),
        nearest_frame_values(Track(times, np.asarray(result.confidence, dtype=float)), grid),
        rule,
    )
    tracks = {
        "baseline": baseline_track,
        "candidate": Track(times, np.where(voiced, result.pitch_hz, 0.0)),
        "candidate_ungated": ungated,
        "hybrid": Track(grid, hybrid),
    }
    return tracks, timings, bounds


def _timing_summary(seconds: Sequence[float], duration_s: float) -> dict[str, float | int]:
    per_audio_second = [value / duration_s for value in seconds]
    return {
        "runs": len(seconds),
        "median_s_per_audio_s": round(statistics.median(per_audio_second), 6),
        "min_s_per_audio_s": round(min(per_audio_second), 6),
        "max_s_per_audio_s": round(max(per_audio_second), 6),
    }


def _load(path: Path) -> parselmouth.Sound:
    return preprocess_audio(load_audio(path))


def evaluate_take(
    take_id: str,
    path: Path,
    detector: Any,
    *,
    runs: int,
    segments: Sequence[Segment],
    tolerance_cents: float,
    rule: HybridRule = NEAREST_OCTAVE,
) -> dict[str, Any]:
    """Score every method on one labelled take, with frame rows for its segments."""
    sound = _load(path)
    labels = wide_reference_labels(sound, tolerance_cents)
    tracks, timings, bounds = _method_tracks(sound, detector, runs, rule)
    sampled = {name: nearest_frame_values(tracks[name], labels.times_s) for name in METHODS}
    duration = sound.get_total_duration()
    segment_rows = []
    for segment in (s for s in segments if s.take_id == take_id):
        inside = (labels.times_s >= segment.start_s) & (labels.times_s <= segment.end_s)
        segment_rows.append(
            {
                "label": segment.label,
                "start_s": segment.start_s,
                "end_s": segment.end_s,
                "metrics": {
                    name: labelled_frame_metrics(labels.hz[inside], sampled[name][inside])
                    for name in METHODS
                },
                "frames": [
                    {
                        "t": round(float(t), 3),
                        "label_hz": None if np.isnan(label) else round(float(label), 1),
                        **{name: round(float(sampled[name][i]), 1) for name in METHODS},
                    }
                    for i in np.flatnonzero(inside)
                    for t, label in [(labels.times_s[i], labels.hz[i])]
                ],
            }
        )
    return {
        "take_id": take_id,
        "duration_s": round(duration, 3),
        "reference": "wide_fixed_range_praat_ac_cc_agreement",
        "baseline_bounds": bounds,
        "metrics": {name: labelled_frame_metrics(labels.hz, sampled[name]) for name in METHODS},
        "timing": {name: _timing_summary(timings[name], duration) for name in TIMED_METHODS},
        "segments": segment_rows,
    }


def ptdb_entries() -> list[Any]:
    """Return the gold-standard PTDB-TUG entries."""
    return [e for e in GOLD_STANDARD_MANIFEST.entries if e.archive_key == "ptdb_tug_speech_data"]


def evaluate_ptdb(
    detector: Any, *, runs: int, limit: int | None, rule: HybridRule = NEAREST_OCTAVE
) -> dict[str, Any]:
    """Score every method on the PTDB-TUG REF rows, per row and pooled over every frame."""
    rows = []
    pooled: dict[str, list[np.ndarray]] = {name: [] for name in ("reference", *METHODS)}
    for entry in ptdb_entries()[:limit]:
        path = download.materialize_entry(GOLD_STANDARD_MANIFEST, entry)
        reference = np.asarray(
            ptdb_tug.parse_reference_track(ptdb_tug.reference_sidecar_path(path).read_text())
        )
        sound = _load(path)
        tracks, timings, bounds = _method_tracks(sound, detector, runs, rule)
        grid = tracks["baseline"].times_s
        estimates = {name: nearest_frame_values(tracks[name], grid) for name in METHODS}
        for name in METHODS:
            aligned_estimate, aligned_reference = pitch_frame_metrics.center_align(
                estimates[name], reference
            )
            pooled[name].append(aligned_estimate)
        pooled["reference"].append(aligned_reference)
        duration = sound.get_total_duration()
        rows.append(
            {
                "entry_id": entry.entry_id,
                "duration_s": round(duration, 3),
                "baseline_bounds": bounds,
                "metrics": {
                    name: pitch_frame_metrics.pitch_reference_metrics(
                        list(reference), estimates[name]
                    )
                    for name in METHODS
                },
                "timing": {
                    name: _timing_summary(timings[name], duration) for name in TIMED_METHODS
                },
            }
        )
    pooled_reference = list(np.concatenate(pooled["reference"])) if rows else []
    return {
        "reference": "ptdb_tug_laryngograph_ref",
        "rows": rows,
        "pooled_metrics": {
            name: pitch_frame_metrics.pitch_reference_metrics(
                pooled_reference, np.concatenate(pooled[name])
            )
            for name in METHODS
        }
        if rows
        else {},
    }


_SUMMARY_COLUMNS = (
    ("octave_error_rate", "octave err"),
    ("gross_pitch_error_rate", "GPE 20%"),
    ("missing_rate", "missing"),
    ("false_voiced_rate", "false voiced"),
    ("vuv_agreement", "V/UV agree"),
    ("fine_pitch_mae_hz", "fine MAE Hz"),
    ("fine_pitch_bias_hz", "fine bias Hz"),
)


def _table_rows(name: str, metrics: dict[str, Any], timing: dict[str, Any] | None) -> str:
    cells = [f"{metrics[key]:.4g}" for key, _ in _SUMMARY_COLUMNS]
    rtf = "" if timing is None else f"{timing['median_s_per_audio_s']:.4g}"
    return f"| {name} | {metrics['mutually_voiced_frames']} | " + " | ".join(cells) + f" | {rtf} |"


def render_summary(results: dict[str, Any]) -> str:
    """Render the per-recording and pooled metric tables as Markdown."""
    header = (
        "| method | scored frames | "
        + " | ".join(title for _, title in _SUMMARY_COLUMNS)
        + " | s per audio s (median) |\n|"
        + "---|" * (len(_SUMMARY_COLUMNS) + 3)
    )
    lines = ["# Neural pitch benchmark", "", f"Runs per recording: {results['runs']}", ""]
    lines += [f"Hybrid rule: {results['hybrid_rule']}", ""]
    for take in results["takes"]:
        ambiguous = take["metrics"]["baseline"]["ambiguous_frames"]
        lines += [
            f"## Take {take['take_id']} ({take['duration_s']} s, {ambiguous} ambiguous frames)",
            "",
            header,
        ]
        lines += [_table_rows(n, take["metrics"][n], take["timing"].get(n)) for n in METHODS]
        for segment in take["segments"]:
            lines += [
                "",
                f"### Segment {segment['label']} ({segment['start_s']}-{segment['end_s']} s)",
                "",
                header,
            ]
            lines += [_table_rows(n, segment["metrics"][n], None) for n in METHODS]
        lines.append("")
    ptdb = results.get("ptdb")
    if ptdb and ptdb["rows"]:
        lines += [f"## PTDB-TUG pooled ({len(ptdb['rows'])} rows)", "", header]
        lines += [_table_rows(n, ptdb["pooled_metrics"][n], None) for n in METHODS]
        lines.append("")
    return "\n".join(lines)


def _parse_take(value: str) -> tuple[str, Path]:
    take_id, sep, path = value.partition("=")
    if not sep or not take_id or not path:
        raise argparse.ArgumentTypeError(f"--take expects ID=PATH, got {value!r}")
    return take_id, Path(path)


def _parse_segment(value: str) -> Segment:
    try:
        take_id, label, window = value.split(":")
        start, end = (float(part) for part in window.split("-"))
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            f"--segment expects TAKE:LABEL:START-END in seconds, got {value!r}"
        ) from exc
    return Segment(take_id, label, start, end)


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--take", type=_parse_take, action="append", default=[], metavar="ID=PATH")
    parser.add_argument(
        "--segment",
        type=_parse_segment,
        action="append",
        default=[],
        metavar="TAKE:LABEL:START-END",
    )
    parser.add_argument("--no-ptdb", action="store_true", help="Skip the PTDB-TUG rows.")
    parser.add_argument("--ptdb-limit", type=int, default=None, help="Score only the first N rows.")
    parser.add_argument("--runs", type=int, default=3, help="Timed runs per method and recording.")
    parser.add_argument("--threads", type=int, default=None, help="ONNX Runtime intra-op threads.")
    parser.add_argument("--agreement-cents", type=float, default=DEFAULT_AGREEMENT_CENTS)
    parser.add_argument(
        "--hybrid-tolerance-cents",
        type=float,
        default=None,
        help="Move a hybrid frame's octave only within this many cents of SwiftF0.",
    )
    parser.add_argument(
        "--hybrid-min-confidence",
        type=float,
        default=None,
        help="Move a hybrid frame's octave only at this SwiftF0 confidence or more.",
    )
    parser.add_argument("--output", type=Path, default=None, help="Run directory to write.")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    args = _parse_args(argv)
    detector = load_candidate(args.threads)
    rule = HybridRule(args.hybrid_tolerance_cents, args.hybrid_min_confidence)
    git = git_metadata()
    output = (
        args.output or ARTIFACTS_DIR / "neural-pitch" / f"{timestamp_slug()}-{git['short_sha']}"
    )
    results: dict[str, Any] = {
        "issue": 1279,
        "candidate": {
            "name": "swift-f0",
            "version": SWIFT_F0_VERSION,
            "model_sha256": SWIFT_F0_MODEL_SHA256,
            "voiced_confidence": SWIFT_F0_VOICED_CONFIDENCE,
            "threads": args.threads,
        },
        "baseline": "extract_pitch_frame_track adaptive bounds, 10 ms step, 16 kHz input",
        "hybrid_rule": rule.describe(),
        "agreement_cents": args.agreement_cents,
        "runs": args.runs,
        "environment": {
            "machine": platform.node(),
            "platform": platform.platform(),
            "processor": platform.processor(),
            "cpu_count": os.cpu_count(),
            "onnxruntime": metadata.version("onnxruntime"),
            "parselmouth": parselmouth.__version__,
        },
        "git": git,
        "takes": [
            evaluate_take(
                take_id,
                path,
                detector,
                runs=args.runs,
                segments=args.segment,
                tolerance_cents=args.agreement_cents,
                rule=rule,
            )
            for take_id, path in args.take
        ],
    }
    if not args.no_ptdb:
        results["ptdb"] = evaluate_ptdb(detector, runs=args.runs, limit=args.ptdb_limit, rule=rule)
    write_json(output / "results.json", results)
    (output / "summary.md").write_text(render_summary(results))
    print(output)


if __name__ == "__main__":
    main()
