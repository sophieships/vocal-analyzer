"""Long takes for the CTC backend's chunked model calls (#1530), the ``--long-takes`` mode.

Usable test-clean utterances (29.5 s or less, MFA word tier equal to the transcript) are joined
end to end in id order into takes. Each utterance is padded with zeros to a whole number of
320-sample model strides, so it starts on the take's frame grid.

- Accuracy takes: the first speaker's utterances until the take reaches 60 s, the second
  speaker's until 300 s. Each is aligned twice, in its own process: ``per-utterance`` (every
  utterance's own file in one model call, times moved onto the take's clock) and ``chunked``
  (the whole take and transcript, as the backend reads a long take).
- Resource takes: the utterances of the third speaker onward until 600 s and until 1,800 s,
  aligned ``chunked`` once each for peak resident memory and time.
- Margin: the accuracy takes read in calls every ``STUDY_STEP_FRAMES`` frames, so each frame
  is read by several calls at different distances from their edges.

Scoring and the report are in ``long_take_report.py``.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import parselmouth

from benchmarks.phone_aligner import corpus, lexicon
from benchmarks.phone_aligner.ctc import fetch_model
from benchmarks.phone_aligner.edits import variants
from benchmarks.phone_aligner.long_take_report import TAKES_FILE, report
from benchmarks.phone_aligner.whisper_forced import MAX_DURATION_S
from benchmarks.reporting import peak_rss_bytes, write_json
from vocal_analyzer.engine import ctc_alignment
from vocal_analyzer.engine.alignment import AlignmentRequest
from vocal_analyzer.engine.audio import load_audio
from vocal_analyzer.engine.ctc_alignment import (
    CHUNK_FRAMES,
    CHUNK_SAMPLES,
    SAMPLE_RATE,
    STRIDE_SAMPLES,
    CtcWav2Vec2AlignmentBackend,
    expected_frames,
)
from vocal_analyzer.models.transcription import TranscriptResult, TranscriptSegment

# (kind, target seconds, first speaker index, speakers it may span; 0 = every later speaker)
TAKES = (("accuracy", 60.0, 0, 1), ("accuracy", 300.0, 1, 1), ("resources", 600.0, 2, 0))
TAKES += (("resources", 1800.0, 2, 0),)
STUDY_STEP_FRAMES = 250
STUDY_BINS = (0, 5, 10, 20, 50, 100, 200, 400)


def compose(out_dir: Path) -> None:
    """Join the utterances of each take and write the takes' WAVs and transcripts."""
    root = corpus.materialize()
    loaded = [corpus.load_utterance(root, key, w) for key, w in corpus.transcripts(root).items()]
    usable = corpus.select(
        [u for u in loaded if u is not None], per_speaker=0, max_duration_s=MAX_DURATION_S, limit=0
    )
    speakers = sorted({u.speaker_id for u in usable})
    words_lexicon = lexicon.load()
    takes = []
    for kind, target, first_speaker, span in TAKES:
        chosen = (
            speakers[first_speaker : first_speaker + span] if span else speakers[first_speaker:]
        )
        parts: list[dict[str, Any]] = []
        audio: list[np.ndarray] = []
        samples_so_far = 0
        for utterance in (u for u in usable if u.speaker_id in chosen):
            if samples_so_far >= target * SAMPLE_RATE:
                break
            clean = variants(utterance.utterance_id, utterance.words)[0]
            pronunciations, _ = lexicon.pronounce(clean, words_lexicon, utterance)
            samples = np.asarray(load_audio(utterance.audio_path).values[0])
            samples = np.pad(samples, (0, -len(samples) % STRIDE_SAMPLES))
            offset = samples_so_far / SAMPLE_RATE
            parts.append(
                {
                    "utterance": utterance.utterance_id,
                    "audio_path": str(utterance.audio_path),
                    "offset_s": offset,
                    "words": list(utterance.words),
                    "pronunciations": [list(p) for p in pronunciations],
                    "times": [
                        [w.start + offset, w.end + offset] for w in utterance.reference_words
                    ],
                }
            )
            audio.append(samples)
            samples_so_far += len(samples)
        path = out_dir / f"take-{kind}-{int(target)}s.wav"
        parselmouth.Sound(np.concatenate(audio), sampling_frequency=SAMPLE_RATE).save(
            str(path), parselmouth.SoundFileFormat.WAV
        )
        takes.append(
            {
                "kind": kind,
                "target_s": target,
                "speakers": sorted({p["utterance"].split("-")[0] for p in parts}),
                "audio_path": str(path),
                "duration_s": samples_so_far / SAMPLE_RATE,
                "parts": parts,
            }
        )
    write_json(out_dir / TAKES_FILE, {"takes": takes})


def _transcript(words: list[str], times: list[list[float]]) -> TranscriptResult:
    return TranscriptResult(
        full_text=" ".join(words),
        segments=[TranscriptSegment(w, s, e) for w, (s, e) in zip(words, times, strict=True)],
        model_name="long-take",
        vowel_formants=[],
    )


def _backend(variant: str, threads: int | None) -> CtcWav2Vec2AlignmentBackend:
    backend = CtcWav2Vec2AlignmentBackend(
        variant=variant, cache_dir=lexicon.MODEL_CACHE, threads=threads
    )
    fetch_model(backend)
    backend.load()
    return backend


def align(out_dir: Path, take_index: int, mode: str, variant: str, threads: int | None) -> None:
    """Align one take in one mode; writes its phones, model calls, times and peak RSS."""
    take = json.loads((out_dir / TAKES_FILE).read_text())["takes"][take_index]
    backend = _backend(variant, threads)
    spent = {"model": 0.0, "trellis": 0.0}
    calls: list[int] = []

    def timed(name: str, function: Any) -> Any:
        def run(*args: Any, **kwargs: Any) -> Any:
            started = time.perf_counter()
            try:
                return function(*args, **kwargs)
            finally:
                spent[name] += time.perf_counter() - started

        return run

    model_call = backend.log_probs

    def counted(samples: np.ndarray) -> np.ndarray:
        calls.append(len(samples))
        return model_call(samples)

    backend.log_probs = timed("model", counted)  # type: ignore[method-assign]
    ctc_alignment.ctc_viterbi = timed("trellis", ctc_alignment.ctc_viterbi)
    started = time.perf_counter()
    phones: list[list[Any]] = []
    if mode == "per-utterance":
        first_word = 0
        for part in take["parts"]:
            result = backend.align(
                AlignmentRequest(
                    Path(part["audio_path"]),
                    _transcript(part["words"], part["times"]),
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
            first_word += len(part["words"])
    else:
        words = [w for part in take["parts"] for w in part["words"]]
        times = [t for part in take["parts"] for t in part["times"]]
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
    write_json(
        out_dir / f"take{take_index}-{mode}.json",
        {
            "phones": phones,
            "model_calls": len(calls),
            "longest_call_samples": max(calls),
            "seconds": round(time.perf_counter() - started, 2),
            "model_seconds": round(spent["model"], 2),
            "trellis_seconds": round(spent["trellis"], 2),
            "peak_rss_bytes": peak_rss_bytes(),
        },
    )


def margin_study(out_dir: Path, take_index: int, variant: str, threads: int | None) -> None:
    """How often a frame's most likely token differs from the same frame read in mid-call.

    The take is read in calls of ``CHUNK_FRAMES`` frames every ``STUDY_STEP_FRAMES`` frames.
    For each frame, the reference is the call in which it lies farthest from an inner edge;
    every other call that reads the frame counts once, binned by its distance in frames from
    that call's nearer inner edge.
    """
    take = json.loads((out_dir / TAKES_FILE).read_text())["takes"][take_index]
    backend = _backend(variant, threads)
    samples = backend.load_samples(Path(take["audio_path"]))
    frames = expected_frames(len(samples))
    starts = [*range(0, frames - CHUNK_FRAMES, STUDY_STEP_FRAMES), frames - CHUNK_FRAMES]
    best = []
    for first in starts:
        offset = first * STRIDE_SAMPLES
        best.append(backend.log_probs(samples[offset : offset + CHUNK_SAMPLES]).argmax(axis=1))
    far = frames  # an edge that is the take's own start or end is no inner edge
    pairs = np.zeros(len(STUDY_BINS))
    differ = np.zeros(len(STUDY_BINS))
    for frame in range(frames):
        readers = [i for i, first in enumerate(starts) if first <= frame < first + CHUNK_FRAMES]
        distance = [
            min(
                frame - starts[i] if starts[i] > 0 else far,
                starts[i] + CHUNK_FRAMES - 1 - frame if starts[i] + CHUNK_FRAMES < frames else far,
            )
            for i in readers
        ]
        reference = readers[int(np.argmax(distance))]
        token = best[reference][frame - starts[reference]]
        for i, d in zip(readers, distance, strict=True):
            if i == reference or d == far:
                continue
            b = int(np.searchsorted(STUDY_BINS, d, side="right")) - 1
            pairs[b] += 1
            differ[b] += best[i][frame - starts[i]] != token
    write_json(
        out_dir / f"take{take_index}-margin.json",
        {
            "step_frames": STUDY_STEP_FRAMES,
            "calls": len(starts),
            "bins": [
                {
                    "from_frames": lo,
                    "to_frames": hi - 1 if hi else None,
                    "pairs": int(n),
                    "differs": round(float(d / n), 4) if n else None,
                }
                for lo, hi, n, d in zip(
                    STUDY_BINS, [*STUDY_BINS[1:], None], pairs, differ, strict=True
                )
            ],
        },
    )


def _stage(*argv: str) -> None:
    subprocess.run([sys.executable, "-m", "benchmarks.phone_aligner.long_takes", *argv], check=True)


def run(out_dir: Path, args: argparse.Namespace) -> Path:
    """Every stage in order, each alignment in its own process so its peak RSS is its own."""
    common = ["--out", str(out_dir), "--ctc-variant", args.ctc_variant]
    common += ["--threads", str(args.threads)] if args.threads else []
    _stage("compose", *common)
    takes = json.loads((out_dir / TAKES_FILE).read_text())["takes"]
    for index, take in enumerate(takes):
        modes = ["per-utterance", "chunked"] if take["kind"] == "accuracy" else ["chunked"]
        for mode in modes:
            print(f"take {index}: {mode}", flush=True)
            _stage("align", "--take", str(index), "--mode", mode, *common)
        if take["kind"] == "accuracy":
            print(f"take {index}: margin", flush=True)
            _stage("margin", "--take", str(index), *common)
    return report(out_dir, args.ctc_variant, args.threads)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("stage", choices=["compose", "align", "margin", "report"])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--take", type=int, default=0)
    parser.add_argument("--mode", choices=["per-utterance", "chunked"], default="chunked")
    parser.add_argument("--ctc-variant", default="int8")
    parser.add_argument("--threads", type=int, default=None)
    args = parser.parse_args(argv)
    if args.stage == "compose":
        compose(args.out)
    elif args.stage == "align":
        align(args.out, args.take, args.mode, args.ctc_variant, args.threads)
    elif args.stage == "margin":
        margin_study(args.out, args.take, args.ctc_variant, args.threads)
    else:
        print(report(args.out, args.ctc_variant, args.threads))


if __name__ == "__main__":
    main()
