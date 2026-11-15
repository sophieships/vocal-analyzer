"""Check chunked CPPS against Praat's whole-recording CPPS, frame by frame.

Each recording is loaded and preprocessed as the analyzer does before CPPS, then
analysed twice: once by Praat's "To PowerCepstrogram" over the whole recording, and
once by the chunked computation ``extract_cpps`` uses for recordings longer than one
chunk. The chunked computation runs on every file, however short, and at each
requested chunk size, so a corpus of short files still exercises its frame grid,
window placement and chunk seams.

The gate (``docs/design/measurement-methods.md``, "Chunked CPPS"): the frame count and
first frame time equal Praat's, and the mean per-frame CPP is within a tolerance of
Praat's that depends on the recording. When the 10 kHz resample has an odd sample
count, every window sits on a whole sample and the tolerance is 0.005 dB. When it has
an even count, every window start is a rounding tie that Praat decides per frame by
floating-point noise, differently on different builds, while the chunked computation
always takes the later sample (decided 2026-11-15); those recordings are held to a
wider tolerance. The report summarises each class and lists the largest per-frame
difference and how many frames differ by more than float noise.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Iterable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path
from typing import Any

import numpy as np
from parselmouth import praat

from benchmarks.normalize import normalize_manifest
from benchmarks.suites import manifest_for_subset
from vocal_analyzer.engine import voice_quality
from vocal_analyzer.engine.audio import load_audio, preprocess_audio

MEAN_TOLERANCE_DB = 0.005
# Recordings with window ties. Forced onto short corpus files, the later-sample rule
# missed Mac Praat by up to 0.096 dB (synthetic 1.2 s vowels); Praat's own wasm build
# missed its Mac build by up to 0.008 dB on the same files.
TIE_MEAN_TOLERANCE_DB = 0.1
FLOAT_NOISE_DB = 1e-9
DEFAULT_SUITES = ("public-seed", "gold-standard")
DEFAULT_CHUNK_FRAMES = (voice_quality._CPPS_CHUNK_FRAMES, 300)


def mean_tolerance_db(*, window_ties: bool) -> float:
    """The largest mean per-frame CPP difference from Praat that passes the gate."""
    return TIE_MEAN_TOLERANCE_DB if window_ties else MEAN_TOLERANCE_DB


def passes_mean_gate(*, window_ties: bool, mean_delta_db: float) -> bool:
    """Whether a recording's chunked mean CPP is close enough to Praat's."""
    return abs(mean_delta_db) <= mean_tolerance_db(window_ties=window_ties)


def measure_file(label: str, path: Path, chunk_sizes: Sequence[int]) -> dict[str, object]:
    """Compare the chunked per-frame CPP of one recording with Praat's."""
    sound = preprocess_audio(load_audio(path))
    cepstrogram = praat.call(
        sound,
        "To PowerCepstrogram",
        voice_quality._CPPS_PITCH_FLOOR_HZ,
        voice_quality._CPPS_TIME_STEP,
        voice_quality._CPPS_MAXIMUM_FREQUENCY_HZ,
        voice_quality._CPPS_PRE_EMPHASIS_HZ,
    )
    praat_frames = int(praat.call(cepstrogram, "Get number of frames"))
    praat_first_time = float(praat.call(cepstrogram, "Get time from frame number", 1))
    whole = voice_quality._cpps_frame_values(cepstrogram)
    del cepstrogram
    frame_count, first_time = voice_quality._cpps_frame_grid(sound)
    resample_samples = sound.resample(voice_quality._CPPS_SAMPLING_FREQUENCY_HZ, 50).n_samples
    window_ties = resample_samples % 2 == 0

    chunked_rows: list[dict[str, object]] = []
    for chunk_frames in chunk_sizes:
        chunked = voice_quality._chunked_cpps_frame_values(
            sound, frame_count, first_time, chunk_frames
        )
        delta = np.abs(chunked - whole)
        mean_delta = float(chunked.mean() - whole.mean())
        chunked_rows.append(
            {
                "chunk_frames": chunk_frames,
                "max_frame_delta_db": float(delta.max()),
                "frames_over_float_noise": int(np.count_nonzero(delta > FLOAT_NOISE_DB)),
                "mean_delta_db": mean_delta,
                "stored_cpps_db": round(float(chunked.mean()), 2),
                "passed": passes_mean_gate(window_ties=window_ties, mean_delta_db=mean_delta),
            }
        )
    grid_equal = frame_count == praat_frames and first_time == praat_first_time
    return {
        "label": label,
        "sample_rate": int(sound.sampling_frequency),
        "duration_s": round(float(sound.get_total_duration()), 3),
        "resample_samples": resample_samples,
        "window_ties": window_ties,
        "frames": praat_frames,
        "grid_equal": grid_equal,
        "praat_stored_cpps_db": round(float(whole.mean()), 2),
        "chunked": chunked_rows,
        "passed": grid_equal and all(row["passed"] for row in chunked_rows),
    }


def _suite_targets(suites: Iterable[str]) -> list[tuple[str, Path]]:
    targets: list[tuple[str, Path]] = []
    for suite in suites:
        normalized = normalize_manifest(manifest_for_subset(suite, "all"))
        for entry_id, path in sorted(normalized.items()):
            targets.append((f"{suite}/{entry_id}", Path(path)))
    return targets


def _audio_targets(paths: Iterable[Path]) -> list[tuple[str, Path]]:
    targets: list[tuple[str, Path]] = []
    for path in paths:
        files = sorted(path.glob("*.wav")) if path.is_dir() else [path]
        targets.extend((file.name, file) for file in files)
    return targets


def render_summary(rows: Sequence[Mapping[str, object]]) -> str:
    """Render one line per window-tie class and chunk size, with that class's tolerance."""
    lines = [
        "| Window ties | Chunk | Recordings | Tolerance (dB) | Largest mean Δ (dB) "
        "| Stored values changed | Failing |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for window_ties in (False, True):
        members = [row for row in rows if row["window_ties"] is window_ties]
        tolerance = mean_tolerance_db(window_ties=window_ties)
        sizes = sorted({result["chunk_frames"] for row in members for result in _results(row)})
        for chunk_frames in sizes:
            pairs = [
                (row, result)
                for row in members
                for result in _results(row)
                if result["chunk_frames"] == chunk_frames
            ]
            worst = max(abs(float(result["mean_delta_db"])) for _, result in pairs)
            changed = sum(
                result["stored_cpps_db"] != row["praat_stored_cpps_db"] for row, result in pairs
            )
            failing = sum(not (result["passed"] and row["grid_equal"]) for row, result in pairs)
            lines.append(
                f"| {'yes' if window_ties else 'no'} | {chunk_frames} | {len(pairs)} | {tolerance} "
                f"| {worst:.1e} | {changed} | {failing} |"
            )
    return "\n".join(lines)


def _results(row: Mapping[str, object]) -> list[dict[str, Any]]:
    chunked = row["chunked"]
    assert isinstance(chunked, list)
    return chunked


def render_markdown(rows: Sequence[Mapping[str, object]]) -> str:
    """Render one table line per recording and chunk size, failures first."""
    lines = [
        "| Recording | Rate | Duration (s) | Frames | Ties | Grid | Chunk | Max frame Δ (dB) "
        "| Frames > noise | Mean Δ (dB) | Stored Praat → chunked | Gate |",
        "|---|---:|---:|---:|---|---|---:|---:|---:|---:|---|---|",
    ]
    for row in sorted(rows, key=lambda row: (bool(row["passed"]), str(row["label"]))):
        for result in _results(row):
            lines.append(
                f"| {row['label']} | {row['sample_rate']} | {row['duration_s']} | {row['frames']} "
                f"| {'yes' if row['window_ties'] else 'no'} "
                f"| {'equal' if row['grid_equal'] else 'DIFFERS'} | {result['chunk_frames']} "
                f"| {result['max_frame_delta_db']:.1e} | {result['frames_over_float_noise']} "
                f"| {result['mean_delta_db']:+.1e} "
                f"| {row['praat_stored_cpps_db']} → {result['stored_cpps_db']} "
                f"| {'pass' if result['passed'] and row['grid_equal'] else 'FAIL'} |"
            )
    return "\n".join(lines)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--suite",
        action="append",
        help=f"Benchmark suite to include (repeatable; default {', '.join(DEFAULT_SUITES)}).",
    )
    parser.add_argument(
        "--audio",
        action="append",
        type=Path,
        default=[],
        help="A WAV file or a directory of WAV files to include (repeatable).",
    )
    parser.add_argument(
        "--chunk-frames",
        action="append",
        type=int,
        help="Chunk size in frames (repeatable; default the production size and 300).",
    )
    parser.add_argument("--workers", type=int, default=2, help="Parallel processes.")
    parser.add_argument("--output", type=Path, help="Write the per-recording rows as JSON.")
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    suites = args.suite if args.suite is not None else [] if args.audio else DEFAULT_SUITES
    targets = _suite_targets(suites) + _audio_targets(args.audio)
    chunk_sizes = tuple(args.chunk_frames or DEFAULT_CHUNK_FRAMES)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        rows = list(
            pool.map(
                partial(measure_file, chunk_sizes=chunk_sizes),
                [label for label, _ in targets],
                [path for _, path in targets],
            )
        )
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(rows, indent=2, allow_nan=False) + "\n")
    print(render_summary(rows))
    print()
    print(render_markdown(rows))
    failed = [row["label"] for row in rows if not row["passed"]]
    print(f"\n{len(rows) - len(failed)} of {len(rows)} recordings pass the CPPS parity gate.")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
