"""Summarize AVID frame comparisons and paired paragraph measurements."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from benchmarks.validation.avid import INTENSITIES, SEXES, Segment
from benchmarks.validation.reference_tracks import score_masked_reference

RESAMPLES = 2000
SEED = 1366
METRICS = ("Dispersion (Hz)", "CPPS (dB)", r"H1\*-H2\* (dB)")


@dataclass(frozen=True)
class PitchRow:
    segment: Segment
    reference: np.ndarray
    estimated: np.ndarray
    start: int
    end: int
    alignment_masked_frames: int


@dataclass(frozen=True)
class ParagraphRow:
    segment: Segment
    dispersion_hz: float | None
    cpps_db: float | None
    corrected_h1_h2_db: float | None

    @property
    def values(self) -> tuple[float | None, ...]:
        return self.dispersion_hz, self.cpps_db, self.corrected_h1_h2_db


def pitch_cells(rows: Sequence[PitchRow]) -> list[tuple[str, list[PitchRow]]]:
    cells = [
        (
            f"{sex} {effort}",
            [row for row in rows if row.segment.sex == sex and row.segment.intensity == effort],
        )
        for sex in SEXES
        for effort in INTENSITIES
    ]
    for effort in ("loud", "veryloud"):
        female = [
            row for row in rows if row.segment.sex == "female" and row.segment.intensity == effort
        ]
        selected = set()
        for speaker in {row.segment.speaker for row in female}:
            voiced = np.concatenate(
                [
                    row.reference[row.reference > 0]
                    for row in female
                    if row.segment.speaker == speaker
                ]
            )
            if voiced.size and voiced.mean() >= 250:
                selected.add(speaker)
        cells.append(
            (
                f"female {effort}, mean EGG ≥250 Hz",
                [row for row in female if row.segment.speaker in selected],
            )
        )
    return cells


def pitch_line(label: str, rows: Sequence[PitchRow]) -> str:
    label = label.replace("veryloud", "very loud")
    speakers = len({row.segment.speaker for row in rows})
    if not rows:
        return f"| {label} | 0 | 0 | 0 | 0 | 0 | — | — | — |"
    ref = np.concatenate([row.reference for row in rows])
    estimated = np.concatenate([row.estimated for row in rows])
    scored = int(np.isfinite(ref).sum())
    counts = f"| {label} | {speakers} | {len(rows)} | {ref.size} | {scored} |"
    if not scored:
        return f"{counts} 0 | — | — | — |"
    metrics = score_masked_reference(ref, estimated)
    mutual = int(metrics["mutually_voiced_frames"])
    octave = f"{100 * metrics['octave_error_rate']:.2f}" if mutual else "—"
    fine = (
        f"{metrics['fine_pitch_mae_hz']:.2f}"
        if mutual and metrics["gross_pitch_error_rate"] < 1
        else "—"
    )
    return f"{counts} {mutual} | {octave} | {fine} | {100 * metrics['vuv_agreement']:.2f} |"


def paired_deltas(rows: Sequence[ParagraphRow], effort: str, metric: int) -> list[float]:
    normal = {
        row.segment.speaker: row.values[metric] for row in rows if row.segment.intensity == "normal"
    }
    deltas = []
    for row in rows:
        base = normal.get(row.segment.speaker)
        value = row.values[metric]
        if row.segment.intensity == effort and base is not None and value is not None:
            deltas.append(value - base)
    return deltas


def bootstrap(deltas: Sequence[float]) -> tuple[float, float] | None:
    """Percentile interval for the mean of the paired speaker deltas."""
    if len(deltas) < 2:
        return None
    generator = np.random.default_rng(SEED)
    samples = generator.choice(deltas, size=(RESAMPLES, len(deltas)), replace=True)
    low, high = np.percentile(samples.mean(axis=1), [2.5, 97.5])
    return float(low), float(high)


def render(
    pitch: Sequence[PitchRow],
    paragraphs: Sequence[ParagraphRow],
) -> str:
    lines = [
        "# AVID effort-stratified validation",
        "",
        "## Sentence pitch by corpus sex label and effort",
        "",
        "| Group | Speakers (n) | Sentences (n) | Frames (n) | Scored frames (n) | "
        "Mutually voiced frames (n) | Octave errors (%) | Fine MAE (Hz) | V/UV agreement (%) |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        *(pitch_line(label, rows) for label, rows in pitch_cells(pitch)),
        "",
        "Octave error uses mutually voiced frames. Fine MAE excludes gross errors above 20% "
        "relative F0 error. V/UV agreement uses verified, finite EGG reference frames. "
        "The ≥250 Hz rows group women by their mean voiced EGG F0 within each effort.",
        "",
        "## Paired paragraph deltas",
        "",
        "| Group | Effort minus normal | Metric | Speaker pairs (n) | Mean delta | 95% interval |",
        "| --- | --- | --- | ---: | ---: | ---: |",
    ]
    for group in ("all", *SEXES):
        rows = [row for row in paragraphs if group == "all" or row.segment.sex == group]
        for effort in ("soft", "loud", "veryloud"):
            label = effort.replace("veryloud", "very loud")
            for metric, name in enumerate(METRICS):
                deltas = paired_deltas(rows, effort, metric)
                interval = bootstrap(deltas)
                mean = f"{np.mean(deltas):+.2f}" if deltas else "—"
                ci = f"{interval[0]:+.2f} to {interval[1]:+.2f}" if interval else "—"
                lines.append(f"| {group} | {label} | {name} | {len(deltas)} | {mean} | {ci} |")
    lines.extend(
        [
            "",
            f"Each speaker contributes one paired difference per metric and effort. "
            f"Intervals use {RESAMPLES:,} speaker-level bootstrap resamples with seed {SEED}.",
        ]
    )
    return "\n".join([*lines, ""])
