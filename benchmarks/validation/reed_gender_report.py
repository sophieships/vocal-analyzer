"""Run the research-local Reed Gender and Language benchmark and print its tables."""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from statistics import median

import numpy as np
import parselmouth

from benchmarks.run import BENCHMARK_ANALYSIS_CONFIG
from benchmarks.validation import reed_gender as reed
from benchmarks.validation import reed_gender_signals as signals
from benchmarks.validation.pitch_frame_metrics import GROSS_PITCH_ERROR_THRESHOLD
from benchmarks.validation.reference_tracks import (
    Track,
    nearest_frame_values,
    score_masked_reference,
)
from vocal_analyzer.engine.analyzer import prepare_analysis_workspace
from vocal_analyzer.engine.audio import load_audio, preprocess_audio
from vocal_analyzer.engine.formants import extract_formants
from vocal_analyzer.engine.pitch import extract_pitch_frame_track
from vocal_analyzer.models.results import FormantResult

logger = logging.getLogger(__name__)


SELECTIONS = {
    "span": "task span (first to last matched anchor)",
    "windows": "matched 4 s anchor windows",
}


@dataclass(frozen=True)
class CaptureTracks:
    """EGG reference and analyzer estimate for one whole capture on the EGG clock."""

    times: np.ndarray
    reference: np.ndarray
    estimate: np.ndarray
    creak: np.ndarray


@dataclass(frozen=True)
class PitchRow:
    """One task's frames from its first to its last matched anchor."""

    speaker: str
    group: str
    alignment: signals.Alignment
    coverage: dict[str, float]
    reference: np.ndarray
    estimate: np.ndarray
    creak: np.ndarray
    in_window: np.ndarray

    def selected(self, selection: str) -> np.ndarray:
        return self.in_window if selection == "windows" else np.ones_like(self.in_window)


def _capture_tracks(stereo: np.ndarray, rate: int, microphone: int) -> CaptureTracks:
    """Run the EGG helper and the shipped tracker once over the whole capture."""
    times, reference, creak = signals.instrumental_reference(stereo[1 - microphone], rate)
    mic = parselmouth.Sound(stereo[microphone] / 32768, rate)
    track = extract_pitch_frame_track(preprocess_audio(mic), time_step=signals.REFERENCE_STEP_S)
    estimate = nearest_frame_values(Track(track.times_s, track.frequencies_hz), times)
    return CaptureTracks(times, reference, estimate, creak)


def _pitch_row(
    speaker: reed.Speaker,
    tracks: CaptureTracks,
    alignment: signals.Alignment,
    duration_s: float,
) -> PitchRow:
    windows = alignment.windows_s
    if not windows:
        raise ValueError("No verified Reed audio spans")
    start_s, stop_s = min(start for start, _ in windows), max(stop for _, stop in windows)
    span = (tracks.times >= start_s) & (tracks.times < stop_s)
    times = tracks.times[span]
    in_window = np.zeros(times.size, dtype=bool)
    for window_start, window_stop in windows:
        in_window |= (times >= window_start) & (times < window_stop)
    reference = tracks.reference[span]
    if not reference.size or np.mean(reference > 0) < 0.02:
        raise ValueError("EGG has fewer than 2% reference-voiced frames")
    frames_s = signals.REFERENCE_STEP_S / duration_s
    return PitchRow(
        speaker.speaker_id,
        speaker.group,
        alignment,
        {"span": min(times.size * frames_s, 1.0), "windows": min(in_window.sum() * frames_s, 1.0)},
        reference,
        tracks.estimate[span],
        tracks.creak[span],
        in_window,
    )


def _analyze_speaker(
    speaker: reed.Speaker, paths: dict[reed.SourceFile, Path]
) -> tuple[dict[str, PitchRow | str], dict[str, FormantResult]]:
    stereo, rate = signals.read_pcm16(paths[speaker.egg])
    if stereo.shape[0] != 2:
        raise ValueError(f"{speaker.egg.name} lacks a separate EGG channel")
    features = (signals.speech_features(stereo[0], rate), signals.speech_features(stereo[1], rate))
    alignments: dict[str, tuple[signals.Alignment, float] | str] = {}
    formants = {}
    for task, source in zip(reed.TASKS, speaker.speech, strict=True):
        sound = load_audio(paths[source])
        workspace = prepare_analysis_workspace(sound, config=BENCHMARK_ANALYSIS_CONFIG)
        formants[task] = extract_formants(
            workspace.sound, workspace.voiced_info, mode="both", analysis=workspace.formant_analysis
        )
        if task == "RAI":
            continue
        try:
            task_features = signals.speech_features(
                sound.values[0] * 32768, int(sound.sampling_frequency)
            )
            alignments[task] = (signals.find_alignment(features, task_features), sound.duration)
        except ValueError as exc:
            alignments[task] = str(exc)
    aligned = {task: row for task, row in alignments.items() if not isinstance(row, str)}
    microphones = {alignment.microphone for alignment, _ in aligned.values()}
    pitch: dict[str, PitchRow | str] = {
        task: row for task, row in alignments.items() if isinstance(row, str)
    }
    if len(microphones) > 1:
        pitch = dict.fromkeys(alignments, "Tasks disagree on microphone channel")
    elif microphones:
        tracks = _capture_tracks(stereo, rate, microphones.pop())
        for task, (alignment, duration_s) in aligned.items():
            try:
                pitch[task] = _pitch_row(speaker, tracks, alignment, duration_s)
            except ValueError as exc:
                pitch[task] = str(exc)
    for task in reed.TASKS[:2]:
        if isinstance(pitch.get(task), str):
            logger.warning("%s %s pitch excluded: %s", speaker.speaker_id, task, pitch[task])
    return {task: pitch[task] for task in alignments}, formants


def _pct(count: float, total: int = 1) -> str:
    return f"{100 * count / total:.2f}%" if total else "n/a"


def _pooled(rows: list[PitchRow], selection: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Concatenate the selected frames' reference, estimate and creak flags."""
    selected = [(row, row.selected(selection)) for row in rows]
    return (
        np.concatenate([row.reference[mask] for row, mask in selected]),
        np.concatenate([row.estimate[mask] for row, mask in selected]),
        np.concatenate([row.creak[mask] for row, mask in selected]),
    )


def _spread(values: list[float]) -> str:
    if not values:
        return "n/a | n/a"
    return f"{_pct(median(values))} | {_pct(min(values))} to {_pct(max(values))}"


def _speaker_spread_table(pitch: list[PitchRow], selection: str) -> list[str]:
    """Median and range across speakers of each speaker's pooled rates."""
    lines = [
        f"## Per-speaker spread, {SELECTIONS[selection]}",
        "",
        "| Group | Speakers | Missing median | Missing range | "
        "Speakers with mutually voiced frames | Octave error median | Octave error range |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for group in reed.GROUPS:
        speakers = sorted({row.speaker for row in pitch if row.group == group})
        missing, octave = [], []
        for speaker in speakers:
            reference, estimate, _ = _pooled(
                [row for row in pitch if row.speaker == speaker], selection
            )
            metrics = score_masked_reference(reference, estimate)
            missing.append(metrics["missing_rate"])
            if metrics["mutually_voiced_frames"]:
                octave.append(metrics["octave_error_rate"])
        lines.append(
            f"| {group} | {len(speakers)} | {_spread(missing)} | "
            f"{len(octave)} | {_spread(octave)} |"
        )
    return [*lines, ""]


def _pitch_tables(pitch: list[PitchRow], selection: str) -> list[str]:
    tables = [
        [
            f"## Pitch by group, {SELECTIONS[selection]}",
            "",
            "| Group | Speakers | Tasks | Scored frames | Reference voiced frames | "
            "Mutually voiced frames | Masked | V/UV agreement | Missing | "
            "Octave error | Gross error |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ],
        [
            f"## EGG creak candidates, {SELECTIONS[selection]}",
            "",
            "| Group | Intervals | Candidate frames | Masked | EGG agreed voiced frames | "
            "Dropped | Halved | Tracked |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ],
    ]
    for group in (*reed.GROUPS, "all"):
        rows = [row for row in pitch if row.group == group or group == "all"]
        if not rows:
            if group != "all":
                tables[0].append(f"| {group} | 0 | 0 | 0 | 0 | 0 | n/a | n/a | n/a | n/a | n/a |")
            tables[1].append(f"| {group} | 0 | 0 | n/a | 0 | n/a | n/a | n/a |")
            continue
        reference, estimate, creak = _pooled(rows, selection)
        masked = int(np.isnan(reference).sum())
        if group != "all":
            metrics = score_masked_reference(reference, estimate)
            cells = [
                _pct(masked, len(reference)),
                _pct(metrics["vuv_agreement"]),
                _pct(metrics["missing_rate"]),
            ]
            rates = ("octave_error_rate", "gross_pitch_error_rate")
            cells.extend(
                _pct(metrics[metric]) if metrics["mutually_voiced_frames"] else "n/a"
                for metric in rates
            )
            tables[0].append(
                f"| {group} | {len({row.speaker for row in rows})} | {len(rows)} | "
                f"{metrics['frame_count']:,} | {metrics['reference_voiced_frames']:,} | "
                f"{metrics['mutually_voiced_frames']:,} | "
                f"{' | '.join(cells)} |"
            )
        intervals = sum(
            np.count_nonzero(flags & ~np.r_[False, flags[:-1]])
            for flags in (row.creak & row.selected(selection) for row in rows)
        )
        total = int(creak.sum())
        creak_masked = int(np.count_nonzero(creak & np.isnan(reference)))
        agreed = creak & (reference > 0)
        ratio = estimate[agreed] / reference[agreed]
        rates = (
            _pct(np.count_nonzero(category), ratio.size)
            for category in (
                ratio == 0,
                (ratio >= 0.45) & (ratio <= 0.55),
                np.abs(ratio - 1) <= GROSS_PITCH_ERROR_THRESHOLD,
            )
        )
        tables[1].append(
            f"| {group} | {intervals:,} | {total:,} | {_pct(creak_masked, total)} | "
            f"{ratio.size:,} | {' | '.join(rates)} |"
        )
    return [*tables[0], "", *tables[1], ""]


def _median_hz(values: list[float | None]) -> str:
    valid = [value for value in values if value is not None and value > 0]
    return f"{median(valid):.1f}" if valid else "n/a"


def _formant_table(formants: dict[tuple[str, str], list[FormantResult]]) -> list[str]:
    lines = [
        "## Formant continuity on the primary microphone",
        "",
        "| Group | Task | Whole rows | Per-vowel rows | Vowel segments | "
        "Whole F1 / F2 / F3 / F4 (Hz) | Dispersion (Hz) | Per-vowel F1 / F2 / F3 (Hz) | "
        "Paired median absolute F1 / F2 / F3 difference (Hz) |",
        "| --- | --- | ---: | ---: | ---: | --- | ---: | --- | --- |",
    ]
    names = ("f1_median", "f2_median", "f3_median")
    for (group, task), rows in formants.items():
        whole = [row.whole_recording for row in rows if row.whole_recording is not None]
        vowels = [row.per_vowel for row in rows if row.per_vowel is not None]
        whole_hz = [
            _median_hz([getattr(row, key) for row in whole]) for key in (*names, "f4_median")
        ]
        vowel_hz = [_median_hz([getattr(row.aggregate, key) for row in vowels]) for key in names]
        paired_hz = []
        for key in names:
            pairs = [
                (getattr(row.whole_recording, key), getattr(row.per_vowel.aggregate, key))
                for row in rows
                if row.whole_recording is not None and row.per_vowel is not None
            ]
            differences = [abs(a - b) for a, b in pairs if a and b]
            paired_hz.append(f"{median(differences):.1f}" if differences else "n/a")
        dispersion = _median_hz([row.formant_dispersion_hz for row in whole])
        segments = sum(len(row.vowel_segments) for row in vowels)
        lines.append(
            f"| {group} | {task} | {len(whole)} | {len(vowels)} | {segments:,} | "
            f"{' / '.join(whole_hz)} | {dispersion} | "
            f"{' / '.join(vowel_hz)} | {' / '.join(paired_hz)} |"
        )
    return lines


def run(cache: Path) -> str:
    cohort = reed.load_cohort(cache)
    sources = [source for speaker in cohort for source in (speaker.egg, *speaker.speech)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        paths = dict(
            zip(
                sources,
                pool.map(lambda source: reed.download_wav(cache, source), sources),
                strict=True,
            )
        )
    pitch = []
    coverage = [
        "## Local pitch coverage by speaker",
        "",
        "| Speaker code | Group | Word list | Performed story |",
        "| --- | --- | --- | --- |",
    ]
    formants: dict[tuple[str, str], list[FormantResult]] = {}
    for index, speaker in enumerate(cohort, 1):
        logger.info("Analyzing speaker %d/%d", index, len(cohort))
        pitch_rows, formant_rows = _analyze_speaker(speaker, paths)
        pitch.extend(row for row in pitch_rows.values() if isinstance(row, PitchRow))
        statuses = [
            f"Scored (span {_pct(row.coverage['span'])}, windows {_pct(row.coverage['windows'])})"
            if isinstance(row, PitchRow)
            else f"Unscored ({row})"
            for row in pitch_rows.values()
        ]
        coverage.append(f"| {speaker.speaker_id} | {speaker.group} | {' | '.join(statuses)} |")
        for task, result in formant_rows.items():
            formants.setdefault((speaker.group, task), []).append(result)
    alignment_summary = ""
    if pitch:
        min_correlation = min(row.alignment.correlation for row in pitch)
        min_margin = min(row.alignment.margin for row in pitch)
        max_spread = max(row.alignment.spread_s for row in pitch)
        coverage_range = ", ".join(
            f"{SELECTIONS[selection]} {_pct(min(row.coverage[selection] for row in pitch))} to "
            f"{_pct(max(row.coverage[selection] for row in pitch))}"
            for selection in SELECTIONS
        )
        alignment_summary = (
            f" Minimum median anchor correlation {min_correlation:.2f}, minimum channel score "
            f"margin {min_margin:.2f}, maximum anchor offset spread {max_spread:.2f} s. "
            f"Task coverage: {coverage_range}."
        )
    size = sum(source.size_bytes for source in sources)
    return "\n".join(
        [
            f"Reed release 1.1 ({reed.DATASET_DOI}). Completed 1 corpus run. "
            f"Cached {len(sources)} WAVs ({size:,} bytes).",
            f"Pitch scored on {len(pitch)} of {2 * len(cohort)} tasks.{alignment_summary}",
            "",
            *(
                line
                for selection in SELECTIONS
                for line in (
                    *_pitch_tables(pitch, selection),
                    *_speaker_spread_table(pitch, selection),
                )
            ),
            *coverage,
            "",
            *_formant_table(formants),
        ]
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print(run(reed.CACHE))
