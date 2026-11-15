"""Check chunked CPPS against Praat's whole-recording CPPS, frame by frame.

Each recording is loaded and preprocessed as the analyzer does before CPPS, then
analysed twice: once by Praat's "To PowerCepstrogram" over the whole recording, and
once by the chunked computation ``extract_cpps`` uses for recordings longer than one
chunk. The chunked computation runs on every file at least one analysis window
(100 ms) long, however short, and at each requested chunk size, so a corpus of short
files still exercises its frame grid, window placement and chunk seams. Shorter files
are listed as skipped: Praat shortens its window to such a recording, the chunks do
not, and production analyses them whole.

The gate (``docs/design/measurement-methods.md``, "Chunked CPPS"): the frame count and
first frame time equal Praat's, the stored CPPS is missing in both or in neither (as
for silence), and the mean per-frame CPP is within a tolerance of Praat's that depends
on the recording's class:

- No window ties: every window sits on a whole 10 kHz sample, and the chunks read the
  samples Praat reads. Tolerance 0.005 dB.
- Window ties: every window start falls halfway between two samples. Praat decides
  each by floating-point rounding, differently on different builds, and the chunks
  always take the later sample (decided 2026-11-15). On voice recordings the effect
  varies from frame to frame and largely averages out. Tolerance 0.1 dB.
- Tones: synthetic pure tones and constant input, generated on every run. Every frame
  meets the tie with the same signal phase, so the effect does not average out and
  these signals are the known exception to the voice bound. They are measured as a
  class of their own with a bound just above their measured difference, so a change
  that makes them worse fails.

The report summarises each class and lists the largest per-frame difference and how
many frames differ by more than float noise.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Iterable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
import parselmouth
from parselmouth import praat

from benchmarks.normalize import normalize_manifest
from benchmarks.suites import manifest_for_subset
from vocal_analyzer.engine import voice_quality
from vocal_analyzer.engine.audio import load_audio, preprocess_audio

NO_TIES = "no ties"
TIES = "ties"
TONES = "tones"
SHORTER_THAN_WINDOW = "shorter than the window"
MEAN_TOLERANCE_DB = {
    NO_TIES: 0.005,
    # Voice recordings with window ties. Forced onto short corpus files, the later-sample
    # rule missed Mac Praat by up to 0.096 dB (synthetic 1.2 s vowels); Praat's own wasm
    # build missed its Mac build by up to 0.008 dB on the same files.
    TIES: 0.1,
    # Measured on macOS arm64, 2026-11-15: 60 s sine at 255 Hz +0.573 dB, at 180 Hz
    # +0.202 dB, 12 s of constant 0.2 +0.298 dB.
    TONES: 0.6,
}
FLOAT_NOISE_DB = 1e-9
DEFAULT_SUITES = ("public-seed", "gold-standard")
DEFAULT_CHUNK_FRAMES = (voice_quality._CPPS_CHUNK_FRAMES, 300)
TONE_SAMPLE_RATE = 16_000
TONE_SIGNALS = ("sine-255hz-60s", "sine-180hz-60s", "constant-12s")


def passes_mean_gate(*, signal_class: str, mean_delta_db: float) -> bool:
    """Whether a recording's chunked mean CPP is close enough to Praat's."""
    return abs(mean_delta_db) <= MEAN_TOLERANCE_DB[signal_class]


def tone_sound(label: str) -> parselmouth.Sound:
    """One of ``TONE_SIGNALS`` at amplitude 0.2."""
    if label == "constant-12s":
        return parselmouth.Sound(np.full(12 * TONE_SAMPLE_RATE, 0.2), TONE_SAMPLE_RATE)
    frequency = {"sine-255hz-60s": 255.0, "sine-180hz-60s": 180.0}[label]
    t = np.arange(60 * TONE_SAMPLE_RATE) / TONE_SAMPLE_RATE
    return parselmouth.Sound(0.2 * np.sin(2 * np.pi * frequency * t), TONE_SAMPLE_RATE)


def measure_file(label: str, path: Path, chunk_sizes: Sequence[int]) -> dict[str, object]:
    """Compare the chunked per-frame CPP of one recording with Praat's."""
    return measure_sound(label, preprocess_audio(load_audio(path)), chunk_sizes)


def measure_tone(label: str, chunk_sizes: Sequence[int]) -> dict[str, object]:
    """Compare the chunked per-frame CPP of one of ``TONE_SIGNALS`` with Praat's."""
    return measure_sound(label, tone_sound(label), chunk_sizes, tone=True)


def measure_sound(
    label: str, sound: parselmouth.Sound, chunk_sizes: Sequence[int], *, tone: bool = False
) -> dict[str, object]:
    """Compare the chunked per-frame CPP of one sound with Praat's."""
    resampled = sound.resample(voice_quality._CPPS_SAMPLING_FREQUENCY_HZ, 50)
    frame_count, first_time = voice_quality._cpps_frame_grid(sound)
    _, window_ties = voice_quality._cpps_first_window(sound, resampled, first_time)
    row: dict[str, object] = {
        "label": label,
        "sample_rate": int(sound.sampling_frequency),
        "duration_s": round(float(sound.get_total_duration()), 3),
        "resample_samples": resampled.n_samples,
        "window_ties": window_ties,
        "frames": frame_count,
    }
    del resampled
    if sound.dx * sound.n_samples < voice_quality._CPPS_WINDOW_DURATION:
        return {**row, "class": SHORTER_THAN_WINDOW, "chunked": [], "passed": True}
    signal_class = TONES if tone else TIES if window_ties else NO_TIES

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
    praat_stored = voice_quality._stored_cpps_db(whole)

    chunked_rows: list[dict[str, object]] = []
    for chunk_frames in chunk_sizes:
        chunked = voice_quality._chunked_cpps_frame_values(
            sound, frame_count, first_time, chunk_frames
        )
        delta = np.abs(chunked - whole)
        stored = voice_quality._stored_cpps_db(chunked)
        if stored is None or praat_stored is None:
            # extract_cpps reports no value; the gate asks that both report none.
            mean_delta = None
            passed = stored is None and praat_stored is None
        else:
            mean_delta = float(chunked.mean() - whole.mean())
            passed = passes_mean_gate(signal_class=signal_class, mean_delta_db=mean_delta)
        chunked_rows.append(
            {
                "chunk_frames": chunk_frames,
                "max_frame_delta_db": float(np.nanmax(delta)) if np.isfinite(delta).any() else None,
                "frames_over_float_noise": int(np.count_nonzero(delta > FLOAT_NOISE_DB)),
                "mean_delta_db": mean_delta,
                "stored_cpps_db": stored,
                "passed": passed,
            }
        )
    grid_equal = frame_count == praat_frames and first_time == praat_first_time
    return {
        **row,
        "class": signal_class,
        "grid_equal": grid_equal,
        "praat_stored_cpps_db": praat_stored,
        "chunked": chunked_rows,
        "passed": grid_equal and all(result["passed"] for result in chunked_rows),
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
    """Render one line per class and chunk size, with that class's tolerance."""
    lines = [
        "| Class | Chunk | Recordings | Tolerance (dB) | Largest mean Δ (dB) "
        "| Stored values changed | Failing |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for signal_class, tolerance in MEAN_TOLERANCE_DB.items():
        members = [row for row in rows if row["class"] == signal_class]
        sizes = sorted({result["chunk_frames"] for row in members for result in _results(row)})
        for chunk_frames in sizes:
            pairs = [
                (row, result)
                for row in members
                for result in _results(row)
                if result["chunk_frames"] == chunk_frames
            ]
            deltas = [abs(r["mean_delta_db"]) for _, r in pairs if r["mean_delta_db"] is not None]
            worst = f"{max(deltas):.1e}" if deltas else "no value"
            changed = sum(
                result["stored_cpps_db"] != row["praat_stored_cpps_db"] for row, result in pairs
            )
            failing = sum(not (result["passed"] and row["grid_equal"]) for row, result in pairs)
            lines.append(
                f"| {signal_class} | {chunk_frames} | {len(pairs)} | {tolerance} "
                f"| {worst} | {changed} | {failing} |"
            )
    skipped = sum(row["class"] == SHORTER_THAN_WINDOW for row in rows)
    if skipped:
        lines.append(f"| {SHORTER_THAN_WINDOW} (skipped) | — | {skipped} | — | — | — | — |")
    return "\n".join(lines)


def _results(row: Mapping[str, object]) -> list[dict[str, Any]]:
    chunked = row["chunked"]
    assert isinstance(chunked, list)
    return chunked


def _number(value: object, spec: str) -> str:
    return "no value" if value is None else format(value, spec)


def render_markdown(rows: Sequence[Mapping[str, object]]) -> str:
    """Render one table line per recording and chunk size, failures first."""
    lines = [
        "| Recording | Rate | Duration (s) | Frames | Ties | Grid | Chunk | Max frame Δ (dB) "
        "| Frames > noise | Mean Δ (dB) | Stored Praat → chunked | Gate |",
        "|---|---:|---:|---:|---|---|---:|---:|---:|---:|---|---|",
    ]
    for row in sorted(rows, key=lambda row: (bool(row["passed"]), str(row["label"]))):
        if row["class"] == SHORTER_THAN_WINDOW:
            lines.append(
                f"| {row['label']} | {row['sample_rate']} | {row['duration_s']} | {row['frames']} "
                f"| {'yes' if row['window_ties'] else 'no'} | — | — | — | — | — | — "
                f"| skipped: {SHORTER_THAN_WINDOW} |"
            )
        for result in _results(row):
            lines.append(
                f"| {row['label']} | {row['sample_rate']} | {row['duration_s']} | {row['frames']} "
                f"| {'yes' if row['window_ties'] else 'no'} "
                f"| {'equal' if row['grid_equal'] else 'DIFFERS'} | {result['chunk_frames']} "
                f"| {_number(result['max_frame_delta_db'], '.1e')} "
                f"| {result['frames_over_float_noise']} "
                f"| {_number(result['mean_delta_db'], '+.1e')} "
                f"| {_number(row['praat_stored_cpps_db'], '')} → "
                f"{_number(result['stored_cpps_db'], '')} "
                f"| {'pass' if result['passed'] and row['grid_equal'] else 'FAIL'} |"
            )
    return "\n".join(lines)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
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
        futures = [pool.submit(measure_file, label, path, chunk_sizes) for label, path in targets]
        futures += [pool.submit(measure_tone, label, chunk_sizes) for label in TONE_SIGNALS]
        rows = [future.result() for future in futures]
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
