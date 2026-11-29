"""Measure phone-level aligner candidates on held-out LibriSpeech test-clean utterances (#1236).

``uv run --extra transcribe --extra neural python -m benchmarks.phone_aligner.run`` downloads the
corpus and models into the benchmark cache, aligns every selected utterance and its three edited
transcripts with each candidate in its own process (so peak RSS is that candidate's alone), then
scores boundaries and per-vowel spread and writes ``report.json`` and ``report.md``.
"""

from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
import time
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

from benchmarks.phone_aligner import corpus, lexicon, long_takes
from benchmarks.phone_aligner.contract import (
    AlignedPhone,
    PhoneAligner,
    PhoneAlignmentRequest,
    proportional_phones,
)
from benchmarks.phone_aligner.ctc import CtcPhoneAligner
from benchmarks.phone_aligner.edits import KINDS, variants
from benchmarks.phone_aligner.report import render
from benchmarks.phone_aligner.scoring import (
    BoundaryTally,
    Vowel,
    keyed_vowels,
    reference_vowels,
    scored_words,
    spread,
    tokens_for,
)
from benchmarks.phone_aligner.whisper_forced import MAX_DURATION_S, WhisperForcedAligner
from benchmarks.reporting import git_metadata, peak_rss_bytes, timestamp_slug, write_json
from vocal_analyzer.benchmark_reader.paths import ARTIFACTS_DIR
from vocal_analyzer.engine.analyzer import prepare_analysis_workspace
from vocal_analyzer.engine.audio import load_audio
from vocal_analyzer.engine.ctc_alignment import FRAME_ORIGIN_S
from vocal_analyzer.engine.vowel_segments import measure_aligned_vowel_segments
from vocal_analyzer.models.timeline import AlignedVowelSegment

CANDIDATES: dict[str, Callable[[argparse.Namespace], PhoneAligner]] = {
    "ctc": lambda args: CtcPhoneAligner(args.ctc_variant, args.threads),
    "whisper": lambda args: WhisperForcedAligner(args.threads),
}
REFERENCE_ROW = "reference-mfa"
FLOOR_ROW = "floor-reference-words-equal-share"
# The CTC row's clean alignments with frame k's cell moved from [20k + 2.5, 20k + 22.5) ms to
# [20k, 20k + 20) ms: the same paths at the origin the review found closer to MFA. Every CTC
# boundary is the origin plus a multiple of 10 ms, so a uniform shift gives exactly those times.
CTC_ORIGIN_0_ROW = "ctc-cells-from-0ms"


def selection(args: argparse.Namespace) -> tuple[list[corpus.Utterance], int]:
    """The selected utterances and how many transcripts disagreed with their TextGrid."""
    root = corpus.materialize()
    texts = corpus.transcripts(root)
    loaded = [corpus.load_utterance(root, key, words) for key, words in texts.items()]
    usable = [u for u in loaded if u is not None]
    chosen = corpus.select(
        usable, per_speaker=args.per_speaker, max_duration_s=MAX_DURATION_S, limit=args.limit
    )
    return chosen, len(loaded) - len(usable)


def align_candidate(name: str, args: argparse.Namespace, out_dir: Path) -> None:
    """Align every utterance and edit with one candidate; one JSON line per alignment."""
    utterances, _ = selection(args)
    words_lexicon = lexicon.load()
    aligner = CANDIDATES[name](args)
    if not aligner.is_available():
        raise SystemExit(f"{name} needs `--extra transcribe --extra neural`")
    started = time.perf_counter()
    aligner.load()
    load_s = time.perf_counter() - started
    with (out_dir / f"{name}.jsonl").open("w") as output:
        for utterance in utterances:
            for variant in variants(utterance.utterance_id, utterance.words):
                pronunciations, _ = lexicon.pronounce(variant, words_lexicon, utterance)
                record: dict[str, object] = {
                    "utterance": utterance.utterance_id,
                    "kind": variant.kind,
                }
                started = time.perf_counter()
                try:
                    result = aligner.align(
                        PhoneAlignmentRequest(utterance.audio_path, variant.words, pronunciations)
                    )
                    record["phones"] = [
                        [p.label, p.start, p.end, p.word_index, p.confidence] for p in result.phones
                    ]
                except (ValueError, RuntimeError) as exc:
                    record["error"] = f"{type(exc).__name__}: {exc}"
                record["seconds"] = round(time.perf_counter() - started, 4)
                record["audio_s"] = utterance.duration_s
                output.write(json.dumps(record) + "\n")
    write_json(
        out_dir / f"{name}.resources.json",
        {
            "peak_rss_bytes": peak_rss_bytes(),
            "model_bytes": aligner.model_bytes,
            "load_s": round(load_s, 2),
            "backend": aligner.name,
        },
    )


def measure_formants(
    audio_path: Path, rows: dict[str, list[Vowel]]
) -> dict[str, list[tuple[float, float] | None]]:
    """F1 and F2 of every row's vowel intervals, by the app's aligned-vowel measurement."""
    workspace = prepare_analysis_workspace(load_audio(audio_path))
    analysis = workspace.formant_analysis
    if analysis is None:
        return {name: [None] * len(vowels) for name, vowels in rows.items()}
    duration = workspace.sound.get_total_duration()
    result: dict[str, list[tuple[float, float] | None]] = {}
    for name, vowels in rows.items():
        measured: list[tuple[float, float] | None] = []
        for vowel in vowels:
            segments = measure_aligned_vowel_segments(
                [AlignedVowelSegment(vowel.label, vowel.start, vowel.end)],
                workspace.voiced_info,
                analysis.formant,
                sound_duration=duration,
                ceiling_hz=analysis.formant_ceiling_hz,
            )
            measured.append((segments[0].f1, segments[0].f2) if segments else None)
        result[name] = measured
    return result


def _shifted(phones: list[AlignedPhone], offset_s: float) -> list[AlignedPhone]:
    return [
        replace(p, start=round(p.start + offset_s, 4), end=round(p.end + offset_s, 4))
        for p in phones
    ]


def _phones(record: dict[str, object]) -> list[AlignedPhone]:
    return [AlignedPhone(*row) for row in record["phones"]]  # type: ignore[attr-defined]


def score(
    out_dir: Path, utterances: list[corpus.Utterance], args: argparse.Namespace
) -> dict[str, object]:
    words_lexicon = lexicon.load()
    records = {
        name: {
            (r["utterance"], r["kind"]): r
            for r in map(json.loads, (out_dir / f"{name}.jsonl").read_text().splitlines())
        }
        for name in args.candidates
    }
    rows = [FLOOR_ROW, *args.candidates]
    if "ctc" in args.candidates:
        rows.append(CTC_ORIGIN_0_ROW)
    tallies: dict[str, dict[str, dict[str, BoundaryTally]]] = {
        row: {kind: {} for kind in KINDS} for row in rows
    }
    failures = {row: dict.fromkeys(KINDS, 0) for row in rows}
    from_reference = 0
    spread_inputs = []
    for utterance in utterances:
        reference = reference_vowels(utterance)
        rows_vowels = {REFERENCE_ROW: reference}
        for variant in variants(utterance.utterance_id, utterance.words):
            pronunciations, borrowed = lexicon.pronounce(variant, words_lexicon, utterance)
            key = (utterance.utterance_id, variant.kind)
            # A run aligned before a variant kind existed has no record of it; the kind is
            # left out of that run's rows instead of counted as a failure.
            found: dict[str, list[AlignedPhone] | None] = {
                name: None if "error" in records[name][key] else _phones(records[name][key])
                for name in args.candidates
                if key in records[name]
            }
            if variant.kind == "clean":
                from_reference += borrowed
                found[FLOOR_ROW] = list(
                    proportional_phones(utterance.reference_words, pronunciations)
                )
                if (ctc := found.get("ctc")) is not None:
                    found[CTC_ORIGIN_0_ROW] = _shifted(ctc, -FRAME_ORIGIN_S)
            for row, phones in found.items():
                if phones is None:
                    failures[row][variant.kind] += 1
                    continue
                vowels = keyed_vowels(phones, variant.reference_index)
                if variant.kind == "clean" and row != CTC_ORIGIN_0_ROW:
                    rows_vowels[row] = vowels
                for group, words in scored_words(variant).items():
                    tallies[row][variant.kind].setdefault(group, BoundaryTally.empty()).add(
                        reference, vowels, words
                    )
        spread_inputs.append((utterance, rows_vowels))

    tokens: dict[str, list] = {}
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        measured = pool.map(
            measure_formants,
            [u.audio_path for u, _ in spread_inputs],
            [rows_vowels for _, rows_vowels in spread_inputs],
        )
        for (utterance, rows_vowels), formants in zip(spread_inputs, measured, strict=True):
            for row, vowels in rows_vowels.items():
                tokens.setdefault(row, []).extend(
                    tokens_for(utterance.speaker_id, vowels, formants[row])
                )
    resources = {
        name: json.loads((out_dir / f"{name}.resources.json").read_text())
        for name in args.candidates
    }
    for name in args.candidates:
        clean = [
            r for (_, kind), r in records[name].items() if kind == "clean" and "error" not in r
        ]
        resources[name]["median_s_per_audio_s"] = (
            round(statistics.median(r["seconds"] / r["audio_s"] for r in clean), 4)
            if clean
            else None
        )
    return {
        "git": git_metadata(),
        "utterances": len(utterances),
        "speakers": len({u.speaker_id for u in utterances}),
        "audio_s": round(sum(u.duration_s for u in utterances), 1),
        "reference_pronunciations": from_reference,
        "boundaries": {
            row: {
                kind: {g: t.summary() for g, t in groups.items()} for kind, groups in kinds.items()
            }
            for row, kinds in tallies.items()
        },
        "failures": failures,
        "spread": spread(tokens, min_tokens=args.min_tokens),
        "resources": resources,
        "settings": {
            "per_speaker": args.per_speaker,
            "limit": args.limit,
            "ctc_variant": args.ctc_variant,
            "min_tokens": args.min_tokens,
        },
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--candidates", nargs="+", choices=sorted(CANDIDATES), default=["ctc", "whisper"]
    )
    parser.add_argument(
        "--per-speaker", type=int, default=0, help="utterances per speaker; 0 = all"
    )
    parser.add_argument("--limit", type=int, default=0, help="utterances overall; 0 = all")
    parser.add_argument("--ctc-variant", default="int8", choices=["fp32", "int8", "uint8", "fp16"])
    parser.add_argument("--threads", type=int, default=None, help="inference threads per candidate")
    parser.add_argument("--workers", type=int, default=4, help="processes measuring formants")
    parser.add_argument("--min-tokens", type=int, default=10, help="tokens per speaker and vowel")
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--skip-align", action="store_true", help="rescore the JSONL in --out")
    parser.add_argument(
        "--long-takes",
        action="store_true",
        help="CTC chunked model calls on long takes against per-utterance alignment (#1530)",
    )
    parser.add_argument("--align-only", choices=sorted(CANDIDATES), help=argparse.SUPPRESS)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    out_dir = args.out or ARTIFACTS_DIR / "phone-aligner" / timestamp_slug()
    out_dir.mkdir(parents=True, exist_ok=True)
    if args.align_only:
        align_candidate(args.align_only, args, out_dir)
        return
    if args.long_takes:
        print(long_takes.run(out_dir, args))
        return
    utterances, mismatched = selection(args)
    print(
        f"{len(utterances)} utterances; {mismatched} transcripts differ from their TextGrid",
        flush=True,
    )
    if not args.skip_align:
        passed = [
            "--per-speaker",
            str(args.per_speaker),
            "--limit",
            str(args.limit),
            "--ctc-variant",
            args.ctc_variant,
            "--out",
            str(out_dir),
        ]
        if args.threads:
            passed += ["--threads", str(args.threads)]
        for name in args.candidates:
            print(f"aligning with {name}", flush=True)
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "benchmarks.phone_aligner.run",
                    "--align-only",
                    name,
                    *passed,
                ],
                check=True,
            )
    report = score(out_dir, utterances, args)
    report["transcripts_differing_from_textgrid"] = mismatched
    write_json(out_dir / "report.json", report)
    (out_dir / "report.md").write_text(render(report))
    print(out_dir / "report.md")


if __name__ == "__main__":
    main()
