"""Compare automatic vowel nuclei with externally labeled Palette vowel intervals."""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from benchmarks.manifest_palette import SUITE_NAME, build_manifest, ensure_archive
from benchmarks.normalize import save_normalized_audio
from benchmarks.run import analysis_config_for_corridor
from vocal_analyzer.benchmark_reader.paths import CORPUS_DIR
from vocal_analyzer.engine.alignment import parse_mfa_textgrid_words
from vocal_analyzer.engine.analyzer import AnalysisWorkspace, prepare_analysis_workspace
from vocal_analyzer.engine.audio import load_audio
from vocal_analyzer.engine.formants import extract_per_vowel_formants
from vocal_analyzer.engine.pronunciation import base, stress, vowel_class
from vocal_analyzer.engine.vowel_segments import measure_aligned_vowel_segments
from vocal_analyzer.models.results import VowelSegment
from vocal_analyzer.models.timeline import AlignedVowelSegment


def read_vowels(path: Path) -> list[AlignedVowelSegment]:
    """Read ARPAbet vowel intervals from the TextGrid's phone tier."""
    return [
        AlignedVowelSegment(
            label=phone.text,
            start=phone.start,
            end=phone.end,
            vowel_class=vowel,
            stress=stress(phone.text),
        )
        for phone in parse_mfa_textgrid_words(path, tier_names=("phones",))
        if (vowel := vowel_class(phone.text)) is not None
    ]


def match_nucleus(
    interval: AlignedVowelSegment, detected: Iterable[VowelSegment]
) -> VowelSegment | None:
    """Choose the greatest overlap among nuclei whose centers lie in this interval."""
    candidates = (
        nucleus
        for nucleus in detected
        if interval.start <= (nucleus.start_time + nucleus.end_time) / 2 < interval.end
    )
    return max(
        candidates,
        key=lambda nucleus: (
            min(interval.end, nucleus.end_time) - max(interval.start, nucleus.start_time)
        ),
        default=None,
    )


@dataclass
class VowelSamples:
    labeled: int = 0
    detected: int = 0
    aligned: list[VowelSegment] = field(default_factory=list)
    paired: list[tuple[VowelSegment, VowelSegment]] = field(default_factory=list)

    def add(
        self,
        aligned: VowelSegment | None,
        detected: VowelSegment | None,
    ) -> None:
        self.labeled += 1
        self.detected += detected is not None
        if aligned is not None:
            self.aligned.append(aligned)
            if detected is not None:
                self.paired.append((detected, aligned))


def _measure_vowels(
    samples: dict[str, VowelSamples],
    workspace: AnalysisWorkspace,
    intervals: list[AlignedVowelSegment],
) -> None:
    analysis = workspace.formant_analysis
    automatic = (
        extract_per_vowel_formants(workspace.sound, workspace.voiced_info, analysis=analysis)
        if analysis is not None
        else None
    )
    detected = automatic.vowel_segments if automatic else []
    for interval in intervals:
        aligned = (
            measure_aligned_vowel_segments(
                [interval],
                workspace.voiced_info,
                analysis.formant,
                sound_duration=workspace.sound.get_total_duration(),
                ceiling_hz=analysis.formant_ceiling_hz,
            )
            if analysis is not None
            else []
        )
        samples[base(interval.label)].add(
            aligned[0] if aligned else None, match_nucleus(interval, detected)
        )


def _median_hz(values: Iterable[float | None]) -> str:
    present = [value for value in values if value is not None]
    return f"{median(present):.1f} ({len(present)})" if present else "-"


def _render(samples: dict[str, VowelSamples], files: int, total: int, speakers: int) -> str:
    lines = [
        "# Palette vowel formants",
        "",
        f"{files} of {total} sentence recordings analyzed across {speakers} speakers.",
        "The TextGrids supply phone labels and intervals. Both readings are recomputed from",
        "the pinned WAVs using the run's corridor setting. A nucleus matches when",
        "its center falls inside the labeled interval. If several qualify, the one with the",
        "greatest overlap is used. Stress levels are pooled within each ARPAbet vowel.",
        "",
        "| Vowel | Labeled | Matched | Aligned measured | Paired | "
        "Median aligned F1 / F2 / F3 (Hz, n) | Median automatic - aligned F1 / F2 / F3 (Hz, n) |",
        "| --- | ---: | ---: | ---: | ---: | --- | --- |",
    ]
    for label, group in sorted(samples.items()):
        levels = []
        offsets = []
        for formant in ("f1", "f2", "f3"):
            levels.append(_median_hz(getattr(segment, formant) for segment in group.aligned))
            pairs = [(getattr(auto, formant), getattr(ref, formant)) for auto, ref in group.paired]
            offsets.append(_median_hz(a - b for a, b in pairs if a is not None and b is not None))
        lines.append(
            f"| {label} | {group.labeled} | {group.detected} | {len(group.aligned)} | "
            f"{len(group.paired)} | {' / '.join(levels)} | {' / '.join(offsets)} |"
        )
    return "\n".join(lines) + "\n"


def report_for_run(run_dir: Path) -> str:
    """Read a complete Palette run and return its aggregate phone-interval comparison."""
    metadata = json.loads((run_dir / "metadata.json").read_text())
    if metadata["suite"] != SUITE_NAME:
        raise ValueError("Expected a Palette benchmark run")
    config = analysis_config_for_corridor(metadata.get("corridor", "off"))
    entry_ids = {row["entry_id"] for row in json.loads((run_dir / "results.json").read_text())}
    samples: dict[str, VowelSamples] = defaultdict(VowelSamples)
    speakers = set()
    files = 0
    with ZipFile(ensure_archive()) as archive:
        manifest = build_manifest(archive.namelist())
        scratch_root = CORPUS_DIR / SUITE_NAME
        scratch_root.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=scratch_root) as scratch:
            scratch_path = Path(scratch)
            grid = scratch_path / "phone_intervals.TextGrid"
            source = scratch_path / "source.wav"
            path = scratch_path / "analysis.wav"
            for entry in manifest.entries:
                if entry.entry_id not in entry_ids:
                    continue
                files += 1
                speakers.add(entry.speaker_id)
                reference = entry.reference_source or {}
                grid_member = str(reference["textgrid_member"])
                grid.write_bytes(archive.read(grid_member))
                source.write_bytes(archive.read(grid_member.removesuffix(".TextGrid") + ".wav"))
                save_normalized_audio(load_audio(source), path)
                workspace = prepare_analysis_workspace(
                    load_audio(path), config=config, file_path=str(path)
                )
                _measure_vowels(samples, workspace, read_vowels(grid))
    return _render(samples, files, len(manifest.entries), len(speakers))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    args = parser.parse_args()
    print(report_for_run(args.run_dir), end="")


if __name__ == "__main__":
    main()
