"""Long takes for the CTC backend's windows (#1530), the ``--long-takes`` mode of ``run.py``.

For each target length, one speaker's usable test-clean utterances (29.5 s or less, MFA word
tier equal to the transcript) are joined end to end in id order into one take until it reaches
the target. The take is aligned three ways, each in its own process so peak RSS is that run's:

- ``per-utterance``: every utterance's own file in one call, times moved onto the take's clock;
- ``windowed-reference``: the whole take, with MFA's word times as the transcript's;
- ``windowed-recogniser``: the whole take, with the word times the benchmark's Whisper forced
  alignment gives each utterance (``whisper_forced.py``). An utterance whose words Whisper
  splits differently is left out of the take.

Scoring pairs every vowel of the windowed run with the same vowel (word, position in word) of
the per-utterance run, for all vowels and for vowels whose per-utterance midpoint is within
``EDGE_DISTANCE_S`` of a window edge, the edges coming from the backend's own planner.
"""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
import time
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np
import parselmouth

from benchmarks.phone_aligner import corpus, lexicon
from benchmarks.phone_aligner.contract import PhoneAlignmentRequest
from benchmarks.phone_aligner.ctc import fetch_model
from benchmarks.phone_aligner.edits import variants
from benchmarks.phone_aligner.whisper_forced import MAX_DURATION_S, WhisperForcedAligner
from benchmarks.reporting import git_metadata, peak_rss_bytes, write_json
from vocal_analyzer.engine.alignment import AlignmentRequest
from vocal_analyzer.engine.audio import load_audio
from vocal_analyzer.engine.ctc_alignment import (
    FRAME_STEP_S,
    SAMPLE_RATE,
    STRIDE_SAMPLES,
    CtcWav2Vec2AlignmentBackend,
)
from vocal_analyzer.engine.ctc_windows import PAUSE_LIMIT_S, plan_windows
from vocal_analyzer.engine.pronunciation import is_vowel
from vocal_analyzer.models.transcription import TranscriptResult, TranscriptSegment

TARGETS_S = (60.0, 300.0)
EDGE_DISTANCE_S = 1.0
MODES = ("per-utterance", "windowed-reference", "windowed-recogniser", "windowed-recogniser-padded")
# The padded mode treats no gap as a pause, so every cut is a padded word-boundary cut.
PAUSE_LIMITS_S = {"windowed-recogniser-padded": math.inf}
TAKES_FILE = "long-takes.json"


def compose(out_dir: Path, threads: int | None) -> None:
    """Join the utterances of each take, time them with Whisper, and write the takes' WAVs."""
    root = corpus.materialize()
    loaded = [corpus.load_utterance(root, key, w) for key, w in corpus.transcripts(root).items()]
    usable = corpus.select(
        [u for u in loaded if u is not None], per_speaker=0, max_duration_s=MAX_DURATION_S, limit=0
    )
    speakers = sorted({u.speaker_id for u in usable})
    words_lexicon = lexicon.load()
    whisper = WhisperForcedAligner(threads)
    whisper.load()
    takes = []
    for speaker, target in zip(speakers, TARGETS_S, strict=False):
        parts: list[dict[str, Any]] = []
        audio: list[np.ndarray] = []
        skipped = 0
        samples_so_far = 0
        for utterance in (u for u in usable if u.speaker_id == speaker):
            if samples_so_far >= target * SAMPLE_RATE:
                break
            clean = variants(utterance.utterance_id, utterance.words)[0]
            pronunciations, _ = lexicon.pronounce(clean, words_lexicon, utterance)
            try:
                timed = whisper.align(
                    PhoneAlignmentRequest(utterance.audio_path, utterance.words, pronunciations)
                )
            except ValueError:
                skipped += 1
                continue
            samples = np.asarray(load_audio(utterance.audio_path).values[0])
            # Zeros to a whole number of model strides, so every utterance starts on the
            # take's frame grid and the per-utterance frames are the take's frames.
            samples = np.pad(samples, (0, -len(samples) % STRIDE_SAMPLES))
            offset = samples_so_far / SAMPLE_RATE
            parts.append(
                {
                    "utterance": utterance.utterance_id,
                    "audio_path": str(utterance.audio_path),
                    "offset_s": offset,
                    "words": list(utterance.words),
                    "pronunciations": [list(p) for p in pronunciations],
                    "reference": [
                        [w.start + offset, w.end + offset] for w in utterance.reference_words
                    ],
                    "recogniser": [[w.start + offset, w.end + offset] for w in timed.word_segments],
                }
            )
            audio.append(samples)
            samples_so_far += len(samples)
        path = out_dir / f"take-{int(target)}s-{speaker}.wav"
        parselmouth.Sound(np.concatenate(audio), sampling_frequency=SAMPLE_RATE).save(
            str(path), parselmouth.SoundFileFormat.WAV
        )
        takes.append(
            {
                "speaker": speaker,
                "target_s": target,
                "audio_path": str(path),
                "duration_s": samples_so_far / SAMPLE_RATE,
                "whisper_skipped": skipped,
                "parts": parts,
            }
        )
    write_json(out_dir / TAKES_FILE, {"recogniser": whisper.name, "takes": takes})


def _source(mode: str) -> str:
    """Which word times a windowed mode gives the backend."""
    return "reference" if mode == "windowed-reference" else "recogniser"


def _transcript(words: list[str], times: list[list[float]]) -> TranscriptResult:
    return TranscriptResult(
        full_text=" ".join(words),
        segments=[TranscriptSegment(w, s, e) for w, (s, e) in zip(words, times, strict=True)],
        model_name="long-take",
        vowel_formants=[],
    )


def align(out_dir: Path, take_index: int, mode: str, variant: str, threads: int | None) -> None:
    """Align one take in one mode; writes its phones, unaligned words, time and peak RSS."""
    take = json.loads((out_dir / TAKES_FILE).read_text())["takes"][take_index]
    backend = CtcWav2Vec2AlignmentBackend(
        variant=variant,
        cache_dir=lexicon.MODEL_CACHE,
        threads=threads,
        pause_limit_s=PAUSE_LIMITS_S.get(mode, PAUSE_LIMIT_S),
    )
    fetch_model(backend)
    backend.load()
    phones: list[list[Any]] = []
    unaligned: list[list[Any]] = []
    windows: list[int] = []
    started = time.perf_counter()
    if mode == "per-utterance":
        first_word = 0
        for part in take["parts"]:
            result = backend.align(
                AlignmentRequest(
                    Path(part["audio_path"]),
                    _transcript(part["words"], part["reference"]),
                    "en",
                    tuple(tuple(p) for p in part["pronunciations"]),
                )
            )
            phones += [
                [
                    p.label,
                    p.start + part["offset_s"],
                    p.end + part["offset_s"],
                    p.word_index + first_word,
                ]
                for p in result.phone_segments
                if p.word_index is not None
            ]
            windows.append(int(result.metadata["windows"]))
            first_word += len(part["words"])
    else:
        source = _source(mode)
        words = [w for part in take["parts"] for w in part["words"]]
        times = [t for part in take["parts"] for t in part[source]]
        pronunciations = tuple(tuple(p) for part in take["parts"] for p in part["pronunciations"])
        result = backend.align(
            AlignmentRequest(
                Path(take["audio_path"]), _transcript(words, times), "en", pronunciations
            )
        )
        phones = [
            [p.label, p.start, p.end, p.word_index]
            for p in result.phone_segments
            if p.word_index is not None
        ]
        unaligned = [[u.word_index, u.text, u.reason] for u in result.unaligned_words]
        windows.append(int(result.metadata["windows"]))
    write_json(
        out_dir / f"take{take_index}-{mode}.json",
        {
            "phones": phones,
            "unaligned": unaligned,
            "windows": windows,
            "seconds": round(time.perf_counter() - started, 2),
            "peak_rss_bytes": peak_rss_bytes(),
        },
    )


def _vowels(phones: list[list[Any]]) -> dict[tuple[int, int], tuple[float, float]]:
    keyed: dict[tuple[int, int], tuple[float, float]] = {}
    seen: dict[int, int] = {}
    for label, start, end, word in phones:
        if is_vowel(label):
            position = seen.get(word, 0)
            seen[word] = position + 1
            keyed[(word, position)] = (start, end)
    return keyed


def _summary(errors_ms: list[float]) -> dict[str, float | None]:
    if not errors_ms:
        return {"median_ms": None, "p90_ms": None, "within_20ms": None}
    values = np.asarray(errors_ms)
    return {
        "median_ms": round(float(np.median(values)), 1),
        "p90_ms": round(float(np.percentile(values, 90)), 1),
        "within_20ms": round(float((values <= 20).mean()), 4),
    }


def score_take(out_dir: Path, take_index: int, take: dict[str, Any]) -> dict[str, Any]:
    baseline_run = json.loads((out_dir / f"take{take_index}-per-utterance.json").read_text())
    baseline = _vowels(baseline_run["phones"])
    rows: dict[str, Any] = {
        "per-utterance": {
            "peak_rss_bytes": baseline_run["peak_rss_bytes"],
            "seconds": baseline_run["seconds"],
            "windows": sum(baseline_run["windows"]),
        }
    }
    for mode in MODES[1:]:
        run = json.loads((out_dir / f"take{take_index}-{mode}.json").read_text())
        times = [t for part in take["parts"] for t in part[_source(mode)]]
        plan = plan_windows(
            take["duration_s"],
            times,
            grid_s=FRAME_STEP_S,
            pause_s=PAUSE_LIMITS_S.get(mode, PAUSE_LIMIT_S),
        )
        edges = [w.start_s for w in plan.windows[1:]] + [w.end_s for w in plan.windows[:-1]]
        windowed = _vowels(run["phones"])
        groups: dict[str, dict[str, list[float]]] = {
            "all": {"onset": [], "offset": []},
            "near_edge": {"onset": [], "offset": []},
        }
        missing = {"all": 0, "near_edge": 0}
        no_overlap = {"all": 0, "near_edge": 0}
        counts = {"all": 0, "near_edge": 0}
        for key, (start, end) in baseline.items():
            middle = (start + end) / 2
            names = ["all"]
            if any(abs(middle - edge) <= EDGE_DISTANCE_S for edge in edges):
                names.append("near_edge")
            for name in names:
                counts[name] += 1
                if key not in windowed:
                    missing[name] += 1
                    continue
                w_start, w_end = windowed[key]
                groups[name]["onset"].append(abs(w_start - start) * 1000)
                groups[name]["offset"].append(abs(w_end - end) * 1000)
                no_overlap[name] += min(end, w_end) <= max(start, w_start)
        ordered = run["phones"]
        out_of_order = sum(b[1] < a[2] - 1e-9 for a, b in pairwise(ordered))
        rows[mode] = {
            "windows": len(plan.windows),
            "padded_cuts": sum(w.trail_filler for w in plan.windows),
            "unaligned_words": len(run["unaligned"]),
            "phones_starting_before_previous_end": out_of_order,
            "peak_rss_bytes": run["peak_rss_bytes"],
            "seconds": run["seconds"],
            **{
                name: {
                    "vowels": counts[name],
                    "missing": missing[name],
                    "no_overlap": no_overlap[name],
                    "onset": _summary(groups[name]["onset"]),
                    "offset": _summary(groups[name]["offset"]),
                }
                for name in groups
            },
        }
    return {
        "speaker": take["speaker"],
        "duration_s": round(take["duration_s"], 2),
        "utterances": len(take["parts"]),
        "whisper_skipped": take["whisper_skipped"],
        "rows": rows,
    }


def _pct(value: float | None) -> str:
    return "-" if value is None else f"{100 * value:.1f} %"


def render(report: dict[str, Any]) -> str:
    lines = ["# CTC windows on long takes (#1530)", ""]
    for take in report["takes"]:
        lines += [
            f"## {take['duration_s']} s, speaker {take['speaker']}, "
            f"{take['utterances']} utterances",
            "",
            "| Row | Vowels | Windows (padded cuts) | Onset median / p90 / within 20 ms "
            "| Offset median / p90 / within 20 ms | Missing | No overlap | Peak RSS |",
            "| --- | ---: | ---: | --- | --- | ---: | ---: | ---: |",
        ]
        base = take["rows"]["per-utterance"]
        lines.append(
            f"| per-utterance | - | {base['windows']} | - | - | - | - "
            f"| {base['peak_rss_bytes'] / 1e6:,.0f} MB |"
        )
        for mode in MODES[1:]:
            row = take["rows"][mode]
            for group in ("all", "near_edge"):
                g = row[group]
                on, off = g["onset"], g["offset"]
                lines.append(
                    f"| {mode}, {group.replace('_', ' ')} | {g['vowels']} "
                    f"| {row['windows']} ({row['padded_cuts']}) "
                    f"| {on['median_ms']} / {on['p90_ms']} ms / {_pct(on['within_20ms'])} "
                    f"| {off['median_ms']} / {off['p90_ms']} ms / {_pct(off['within_20ms'])} "
                    f"| {g['missing']} | {g['no_overlap']} "
                    f"| {row['peak_rss_bytes'] / 1e6:,.0f} MB |"
                )
        lines.append("")
    return "\n".join(lines) + "\n"


def _stage(*argv: str) -> None:
    subprocess.run([sys.executable, "-m", "benchmarks.phone_aligner.long_takes", *argv], check=True)


def run(out_dir: Path, args: argparse.Namespace) -> Path:
    """Compose the takes, align each in every mode in its own process, score, write the report."""
    threads = ["--threads", str(args.threads)] if args.threads else []
    _stage("compose", "--out", str(out_dir), *threads)
    takes = json.loads((out_dir / TAKES_FILE).read_text())["takes"]
    for index in range(len(takes)):
        for mode in MODES:
            print(f"take {index}: {mode}", flush=True)
            _stage(
                "align",
                "--out",
                str(out_dir),
                "--take",
                str(index),
                "--mode",
                mode,
                "--ctc-variant",
                args.ctc_variant,
                *threads,
            )
    report = {
        "git": git_metadata(),
        "ctc_variant": args.ctc_variant,
        "threads": args.threads,
        "takes": [score_take(out_dir, i, take) for i, take in enumerate(takes)],
    }
    write_json(out_dir / "long-takes-report.json", report)
    path = out_dir / "long-takes-report.md"
    path.write_text(render(report))
    return path


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("stage", choices=["compose", "align"])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--take", type=int, default=0)
    parser.add_argument("--mode", choices=MODES, default=MODES[0])
    parser.add_argument("--ctc-variant", default="int8")
    parser.add_argument("--threads", type=int, default=None)
    args = parser.parse_args(argv)
    if args.stage == "compose":
        compose(args.out, args.threads)
    else:
        align(args.out, args.take, args.mode, args.ctc_variant, args.threads)


if __name__ == "__main__":
    main()
