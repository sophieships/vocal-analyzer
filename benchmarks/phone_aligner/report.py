"""Markdown tables of a phone-aligner report, with the licence findings per candidate."""

from __future__ import annotations

from typing import Any

# Code, weights, whether the weights may ship with an MIT app, and what was avoided.
LICENCES = {
    "ctc": (
        "harness MIT; onnxruntime MIT",
        "Apache-2.0 (facebook/wav2vec2-lv-60-espeak-cv-ft; ONNX export onnx-community, Apache-2.0)",
        "yes, with the Apache-2.0 licence text and NOTICE",
        "espeak-ng phonemizer (GPL-3.0) not used: CMUdict (BSD-2-Clause) phones mapped "
        "to espeak symbols",
    ),
    "whisper": (
        "faster-whisper MIT; CTranslate2 MIT",
        "MIT (OpenAI Whisper small; Systran CTranslate2 conversion, MIT)",
        "yes, with the MIT notice",
        "none; pronunciations from CMUdict (BSD-2-Clause)",
    ),
}
NOTE = (
    "Boundary agreement is measured against MFA's automatic LibriSpeech alignments: it measures "
    "agreement with another aligner, with no hand-labelled ground truth."
)


def _pct(value: Any) -> str:
    return "-" if value is None else f"{100 * value:.1f}%"


def _num(value: Any) -> str:
    return "-" if value is None else str(value)


def render(report: dict[str, Any]) -> str:
    lines = [
        "# Phone aligner measurement (#1236)",
        "",
        f"{report['utterances']} LibriSpeech test-clean utterances, {report['speakers']} speakers, "
        f"{report['audio_s']} s; {report['reference_pronunciations']} word tokens outside CMUdict "
        "took the reference alignment's pronunciation.",
        "",
        NOTE,
        "",
        "## Vowel boundaries against MFA (agreement with another aligner)",
        "",
        "| Row | Transcript | Words | Vowels | Onset ≤10/20/25/50 ms | Onset median | "
        "Offset ≤10/20/25/50 ms | Offset median | Missed | Merged | Pron. mismatch words |",
        "| --- | --- | --- | ---: | --- | ---: | --- | ---: | ---: | ---: | ---: |",
    ]
    for row, kinds in report["boundaries"].items():
        for kind, groups in kinds.items():
            for group, s in groups.items():
                within = {
                    edge: " / ".join(_pct(s[edge][f"within_{t}ms"]) for t in (10, 20, 25, 50))
                    for edge in ("onset", "offset")
                }
                lines.append(
                    f"| {row} | {kind} | {group} | {s['vowels']} | {within['onset']} | "
                    f"{_num(s['onset']['median_abs_ms'])} ms | {within['offset']} | "
                    f"{_num(s['offset']['median_abs_ms'])} ms | {_pct(s['missed_share'])} | "
                    f"{_pct(s['merged_share'])} | {s['pronunciation_mismatch_words']} |"
                )
    lines += [
        "",
        "## Per-vowel formant spread (within speaker and vowel, SD in percent)",
        "",
        "| Row | Subset | Groups | Tokens | F1 SD | F2 SD | Joint SD |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row, subsets in report["spread"].items():
        for subset, s in subsets.items():
            lines.append(
                f"| {row} | {subset} | {s['groups']} | {s['tokens']} | {_num(s['f1_sd_pct'])} | "
                f"{_num(s['f2_sd_pct'])} | {_num(s['joint_sd_pct'])} |"
            )
    lines += [
        "",
        "## Resources and failures (one run)",
        "",
        "| Candidate | Peak RSS | Model on disk | Load | Median s per audio s | "
        "Failed alignments |",
        "| --- | ---: | ---: | ---: | ---: | --- |",
    ]
    for name, r in report["resources"].items():
        failed = ", ".join(f"{k} {v}" for k, v in report["failures"][name].items())
        lines.append(
            f"| {name} | {r['peak_rss_bytes'] / 1e6:.0f} MB | {r['model_bytes'] / 1e6:.0f} MB | "
            f"{r['load_s']} s | {_num(r['median_s_per_audio_s'])} | {failed} |"
        )
    lines += [
        "",
        "## Licences",
        "",
        "| Candidate | Code | Weights | Ships with an MIT app | GPL dependency avoided |",
        "| --- | --- | --- | --- | --- |",
    ]
    for name in report["resources"]:
        lines.append(f"| {name} | " + " | ".join(LICENCES[name]) + " |")
    return "\n".join(lines) + "\n"
