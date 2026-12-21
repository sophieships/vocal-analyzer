"""Run saved analysis on the tube-truth corpus and tabulate its error against truth.

Usage: ``python -m benchmarks.tube.report --output benchmarks/.artifacts/tube-truth``.
Analysis uses the default ``AnalysisConfig`` that the app uses.
"""

from __future__ import annotations

import argparse
import logging
from collections import defaultdict
from collections.abc import Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
import parselmouth

from benchmarks.reporting import environment_metadata, git_metadata, now_utc, write_json
from benchmarks.tube.corpus import (
    SENTENCES,
    Speaker,
    StaticVowel,
    render_sentence,
    render_static,
    speakers,
    static_vowels,
)
from benchmarks.tube.render import Render
from benchmarks.tube.shapes import REFERENCE_LENGTH_CM
from vocal_analyzer.engine.analyzer import analyze_file
from vocal_analyzer.engine.audio import UnusableAudioError
from vocal_analyzer.engine.formants import _compute_formant_dispersion_hz

F0_BANDS = (("90-160", 0.0, 180.0), ("200-300", 180.0, 325.0), ("350-600", 325.0, 1e9))
FORMANTS = ("f1", "f2", "f3", "f4")


def _true_medians(rendered: Render) -> dict[str, float]:
    """Median true F1-F4 over the frames of a render."""
    tracks = np.array(
        [
            [resonance.frequency_hz for resonance in frame[:4]]
            for frame in rendered.frame_resonances
            if len(frame) >= 4
        ]
    )
    medians = np.median(tracks, axis=0)
    return {name: float(value) for name, value in zip(FORMANTS, medians, strict=True)}


def _measure(entry_id: str, rendered: Render, wav_dir: Path) -> dict[str, Any]:
    path = wav_dir / f"{entry_id}.wav"
    parselmouth.Sound(rendered.samples, rendered.sample_rate_hz).save(str(path), "WAV")
    truth = _true_medians(rendered)
    row: dict[str, Any] = {
        "entry_id": entry_id,
        "true": truth,
        "true_dispersion_hz": _compute_formant_dispersion_hz(**truth),
    }
    try:
        result = analyze_file(path)
    except UnusableAudioError as error:
        return row | {"failure": str(error)}
    whole = result.formants.whole_recording if result.formants else None
    if whole is None:
        return row | {"failure": "no whole-recording formants"}
    return row | {
        "pitch_median_hz": result.pitch.median,
        "measured": {name: getattr(whole, f"{name}_median") for name in FORMANTS},
        "ceiling_hz": whole.formant_ceiling_hz,
        "dispersion_hz": whole.formant_dispersion_hz,
        "vtl_cm": whole.vtl_cm,
    }


def measure_static(item: StaticVowel, wav_dir: Path) -> dict[str, Any]:
    row = _measure(item.entry_id, render_static(item), wav_dir)
    return row | {
        "kind": "static",
        "shape": item.shape,
        "length_cm": item.length_cm,
        "f0_hz": item.f0_hz,
        "quality": item.quality,
    }


def measure_sentence(speaker: Speaker, sentence: int, wav_dir: Path) -> dict[str, Any]:
    entry_id = f"{speaker.speaker_id}-s{sentence}"
    row = _measure(entry_id, render_sentence(speaker, sentence), wav_dir)
    return row | {
        "kind": "sentence",
        "speaker_id": speaker.speaker_id,
        "sentence": sentence,
        "length_cm": speaker.length_cm,
        "f0_hz": speaker.f0_hz,
        "quality": speaker.quality,
    }


def _percent_error(row: Mapping[str, Any], name: str) -> float | None:
    measured = row.get("measured", {}).get(name)
    if measured is None or measured <= 0:
        return None
    return float(100.0 * (measured / row["true"][name] - 1.0))


def summarize_static(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Per voice quality and F0 band: formant and dispersion error in percent."""
    summary = []
    for quality in sorted({row["quality"] for row in rows}):
        for band, low, high in F0_BANDS:
            group = [r for r in rows if r["quality"] == quality and low <= r["f0_hz"] < high]
            if not group:
                continue
            line: dict[str, Any] = {
                "quality": quality,
                "f0_band_hz": band,
                "renders": len(group),
                "failed": sum("failure" in row for row in group),
            }
            for name in FORMANTS:
                errors = [e for row in group if (e := _percent_error(row, name)) is not None]
                line[f"{name}_median_abs_percent"] = float(np.median(np.abs(errors)))
                line[f"{name}_p95_abs_percent"] = float(np.percentile(np.abs(errors), 95))
            dispersion = [
                100.0 * (row["dispersion_hz"] / row["true_dispersion_hz"] - 1.0)
                for row in group
                if row.get("dispersion_hz")
            ]
            line["dispersion_count"] = len(dispersion)
            line["dispersion_median_percent"] = float(np.median(dispersion))
            line["dispersion_p95_abs_percent"] = float(np.percentile(np.abs(dispersion), 95))
            summary.append(line)
    return summary


def summarize_speakers(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Per voice quality and pitch level: how measured dispersion follows tract scale."""
    summary = []
    keys = sorted({(row["quality"], row["f0_hz"]) for row in rows})
    for quality, f0 in keys:
        by_speaker: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
        for row in rows:
            if row["quality"] == quality and row["f0_hz"] == f0 and row.get("dispersion_hz"):
                by_speaker[row["speaker_id"]].append(row)
        log_scale = []
        log_dispersion = []
        within = []
        length_error = []
        for group in by_speaker.values():
            values = np.log([row["dispersion_hz"] for row in group])
            log_scale.append(np.log(REFERENCE_LENGTH_CM / group[0]["length_cm"]))
            log_dispersion.append(values.mean())
            if len(values) > 1:
                within.append(values.var(ddof=1))
            length_error += [row["vtl_cm"] - row["length_cm"] for row in group]
        slope = float(np.polyfit(log_scale, log_dispersion, 1)[0]) if len(log_scale) > 2 else None
        summary.append(
            {
                "quality": quality,
                "f0_hz": f0,
                "speakers": len(by_speaker),
                "sentences": sum(len(group) for group in by_speaker.values()),
                "scale_slope": slope,
                "within_speaker_sd_percent": float(100.0 * np.sqrt(np.mean(within))),
                "vtl_minus_length_median_cm": float(np.median(length_error)),
            }
        )
    return summary


def render_markdown(
    static: Sequence[Mapping[str, Any]], spoken: Sequence[Mapping[str, Any]]
) -> str:
    lines = [
        "## Static vowels: error against the tract's true resonances",
        "",
        "| Quality | F0 band (Hz) | Renders | Failed | F1 | F2 | F3 | F4 | "
        "Dispersion n | Dispersion |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in static:
        formants = " | ".join(
            f"{row[f'{name}_median_abs_percent']:.1f} ({row[f'{name}_p95_abs_percent']:.1f})"
            for name in FORMANTS
        )
        lines.append(
            f"| {row['quality']} | {row['f0_band_hz']} | {row['renders']} | {row['failed']} | "
            f"{formants} | {row['dispersion_count']} | {row['dispersion_median_percent']:+.1f} "
            f"({row['dispersion_p95_abs_percent']:.1f}) |"
        )
    lines += [
        "",
        "Formant cells: median absolute error in percent (95th percentile). Dispersion: "
        "median signed error in percent (95th percentile of absolute error), against the "
        "shipped dispersion formula applied to the true resonances.",
        "",
        "## Sentences: does measured dispersion follow tract scale?",
        "",
        "| Quality | F0 (Hz) | Speakers | Sentences | Scale slope | Within-speaker SD (%) "
        "| VTL minus true length (cm) |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in spoken:
        lines.append(
            f"| {row['quality']} | {row['f0_hz']:g} | {row['speakers']} | {row['sentences']} | "
            f"{row['scale_slope']:.2f} | {row['within_speaker_sd_percent']:.1f} | "
            f"{row['vtl_minus_length_median_cm']:+.2f} |"
        )
    lines += [
        "",
        "Scale slope: regression of log dispersion on log(17.5 cm / tract length) across "
        "speakers; 1.00 means a 10 % shorter tract reads 10 % higher.",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    logging.disable(logging.WARNING)
    wav_dir = args.output / "wav"
    wav_dir.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        static_jobs = [pool.submit(measure_static, item, wav_dir) for item in static_vowels()]
        sentence_jobs = [
            pool.submit(measure_sentence, speaker, sentence, wav_dir)
            for speaker in speakers()
            for sentence in range(len(SENTENCES))
        ]
        static_rows = [job.result() for job in static_jobs]
        sentence_rows = [job.result() for job in sentence_jobs]
    static_summary = summarize_static(static_rows)
    speaker_summary = summarize_speakers(sentence_rows)
    write_json(
        args.output / "tube-truth.json",
        {
            "created_at": now_utc().isoformat(),
            "git": git_metadata(),
            "environment": environment_metadata(),
            "static_summary": static_summary,
            "speaker_summary": speaker_summary,
            "rows": static_rows + sentence_rows,
        },
    )
    markdown = render_markdown(static_summary, speaker_summary)
    (args.output / "tube-truth.md").write_text(markdown)
    print(markdown)


if __name__ == "__main__":
    main()
