"""PTDB-TUG expansion study across all 20 speakers, with EGG screening (#1367).

Scores the analyzer pitch track on the committed row selection
(``benchmarks.validation.ptdb_tug_rows``) with the gold-standard REF frame metrics
(``ptdb_tug.aligned_reference_frames`` and ``pitch_reference_metrics``) on the same
16 kHz normalized audio the benchmark runs. Each REF frame is then checked against a
second F0 estimate from the row's raw laryngograph WAV (``egg_f0.egg_reference``):
a REF-voiced frame whose EGG estimate is voiced and differs by more than 20 % is
masked, and every figure is reported on unscreened and screened frames side by side.

The report gives the pooled metrics, a table stratified by REF F0, the screening mask
rate per speaker, the REF auxiliary columns on masked and kept frames, per-row
thresholds re-derived as row quantiles with speaker-bootstrap intervals, a
speaker-disjoint check of those thresholds, and the gold-standard rows recomputed
beside their blessed baseline values.

``uv run python -m benchmarks.ptdb_expansion --workers 3``
"""

from __future__ import annotations

import argparse
import json
import math
from collections.abc import Callable, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from functools import partial
from pathlib import Path

import numpy as np
import parselmouth

from benchmarks.download import materialize_manifest
from benchmarks.normalize import normalize_manifest
from benchmarks.ptdb_expansion_markdown import render_markdown
from benchmarks.reporting import git_metadata, timestamp_slug, write_json
from benchmarks.validation import egg_f0, pitch_frame_metrics, ptdb_tug, ptdb_tug_rows
from vocal_analyzer.benchmark_reader.baselines import baseline_root, latest_blessed_baseline
from vocal_analyzer.benchmark_reader.paths import ARTIFACTS_DIR

# REF frame k covers the 32 ms RAPT window starting at k * 10 ms, so its center is
# 16 ms later. A probe of two rows over 0-40 ms offsets put the REF/EGG agreement
# minimum at 16-20 ms.
REF_FRAME_CENTER_S = ptdb_tug.REFERENCE_WINDOW_S / 2
SCREEN_RELATIVE_DISAGREEMENT = 0.20
F0_BANDS: tuple[tuple[str, float, float], ...] = (
    ("<180", 0.0, 180.0),
    ("180-220", 180.0, 220.0),
    ("220-250", 220.0, 250.0),
    ("250-300", 250.0, 300.0),
    (">=300", 300.0, math.inf),
)
# A re-derived threshold is the per-row quantile that this share of rows meets.
THRESHOLD_COVERAGE = 0.95
BOOTSTRAP_ITERATIONS = 2000
BOOTSTRAP_SEED = 1367
BAND_METRICS = (
    "missing_rate",
    "gross_pitch_error_rate",
    "octave_error_rate",
    "fine_pitch_mae_hz",
    "fine_pitch_bias_hz",
)


@dataclass(frozen=True)
class RowFrames:
    """One row's aligned REF columns, analyzer F0 and EGG reference F0 (NaN ambiguous)."""

    entry_id: str
    speaker_id: str
    gold_standard: bool
    reference: np.ndarray
    estimated_hz: np.ndarray
    egg_hz: np.ndarray

    @property
    def masked(self) -> np.ndarray:
        """REF-voiced frames whose EGG estimate is voiced and disagrees beyond the limit."""
        ref = self.reference[:, 0]
        egg = np.nan_to_num(self.egg_hz, nan=0.0)
        both = (ref > 0.0) & (egg > 0.0)
        relative = np.zeros_like(ref)
        relative[both] = np.abs(egg[both] - ref[both]) / ref[both]
        return both & (relative > SCREEN_RELATIVE_DISAGREEMENT)

    def frames(self, screened: bool) -> tuple[np.ndarray, np.ndarray]:
        """Return (REF F0, analyzer F0), without the masked frames when screened."""
        keep = ~self.masked if screened else np.ones(len(self.estimated_hz), dtype=bool)
        return self.reference[keep, 0], self.estimated_hz[keep]


def score_row(job: tuple[str, str, bool, str, str]) -> RowFrames:
    """Align one row's REF and analyzer tracks and read the EGG reference on REF times."""
    entry_id, speaker_id, gold, normalized_path, raw_path = job
    aligned = ptdb_tug.aligned_reference_frames(Path(normalized_path))
    egg = parselmouth.Sound(str(ptdb_tug.egg_sidecar_path(Path(raw_path))))
    frame_index = aligned.first_reference_frame + np.arange(len(aligned.estimated_hz))
    times = frame_index * ptdb_tug.REFERENCE_TIME_STEP_S + REF_FRAME_CENTER_S
    return RowFrames(
        entry_id=entry_id,
        speaker_id=speaker_id,
        gold_standard=gold,
        reference=aligned.reference,
        estimated_hz=aligned.estimated_hz,
        egg_hz=egg_f0.egg_reference(egg.values[0], egg.sampling_frequency, times).f0_hz,
    )


def pooled_metrics(rows: Sequence[RowFrames], screened: bool) -> dict[str, float | int]:
    """Return the REF frame metrics over every frame of every row."""
    pairs = [row.frames(screened) for row in rows]
    return pitch_frame_metrics.pitch_reference_metrics(
        list(np.concatenate([ref for ref, _ in pairs])),
        np.concatenate([est for _, est in pairs]),
    )


def band_table(rows: Sequence[RowFrames], screened: bool) -> list[dict[str, object]]:
    """Return metrics over REF-voiced frames grouped by REF F0 band."""
    table: list[dict[str, object]] = []
    for label, low, high in F0_BANDS:
        refs, ests, speakers = [], [], set()
        for row in rows:
            ref, est = row.frames(screened)
            inside = (ref >= low) & (ref < high)
            if inside.any():
                refs.append(ref[inside])
                ests.append(est[inside])
                speakers.add(row.speaker_id)
        entry: dict[str, object] = {"band_hz": label, "speakers": len(speakers)}
        if refs:
            metrics = pitch_frame_metrics.pitch_reference_metrics(
                list(np.concatenate(refs)), np.concatenate(ests)
            )
            entry["frames"] = metrics["reference_voiced_frames"]
            entry.update({name: metrics[name] for name in BAND_METRICS})
        else:
            entry["frames"] = 0
        table.append(entry)
    return table


def screening_by_speaker(rows: Sequence[RowFrames]) -> list[dict[str, object]]:
    """Return per-speaker counts of REF-voiced, EGG-adjudicated and masked frames."""
    table: list[dict[str, object]] = []
    for speaker_id in ptdb_tug_rows.SPEAKERS:
        own = [row for row in rows if row.speaker_id == speaker_id]
        if not own:
            continue
        voiced = adjudicated = egg_unvoiced = masked = 0
        for row in own:
            ref_voiced = row.reference[:, 0] > 0.0
            egg = row.egg_hz
            voiced += int(ref_voiced.sum())
            adjudicated += int((ref_voiced & (np.nan_to_num(egg, nan=0.0) > 0.0)).sum())
            egg_unvoiced += int((ref_voiced & (egg == 0.0)).sum())
            masked += int(row.masked.sum())
        table.append(
            {
                "speaker_id": speaker_id,
                "rows": len(own),
                "ref_voiced_frames": voiced,
                "egg_adjudicated_frames": adjudicated,
                "egg_unvoiced_frames": egg_unvoiced,
                "masked_frames": masked,
                "mask_rate": round(masked / voiced, 6) if voiced else 0.0,
                "mask_rate_of_adjudicated": round(masked / adjudicated, 6) if adjudicated else 0.0,
            }
        )
    return table


def auxiliary_columns(rows: Sequence[RowFrames]) -> dict[str, dict[str, float | int]]:
    """Return mean REF voicing probability and peak correlation on masked and kept frames."""
    groups: dict[str, list[np.ndarray]] = {"masked": [], "kept_adjudicated": []}
    for row in rows:
        adjudicated = (row.reference[:, 0] > 0.0) & (np.nan_to_num(row.egg_hz, nan=0.0) > 0.0)
        groups["masked"].append(row.reference[row.masked])
        groups["kept_adjudicated"].append(row.reference[adjudicated & ~row.masked])
    summary: dict[str, dict[str, float | int]] = {}
    for name, parts in groups.items():
        frames = np.concatenate(parts) if parts else np.empty((0, 4))
        summary[name] = {"frames": len(frames)}
        for column in ("voicing_probability", "peak_correlation"):
            values = frames[:, ptdb_tug.REFERENCE_COLUMNS.index(column)]
            values = values[np.isfinite(values)]
            summary[name][column] = round(float(values.mean()), 4) if values.size else math.nan
    return summary


def row_metrics(rows: Sequence[RowFrames], screened: bool) -> list[dict[str, float | int]]:
    """Return the REF frame metrics of each row."""
    return [
        pitch_frame_metrics.pitch_reference_metrics(*_as_metric_args(row, screened)) for row in rows
    ]


def _as_metric_args(row: RowFrames, screened: bool) -> tuple[list[float], np.ndarray]:
    ref, est = row.frames(screened)
    return list(ref), est


def derive_threshold(values: Sequence[float], bound: str) -> float:
    """Return the per-row quantile that ``THRESHOLD_COVERAGE`` of rows meet."""
    quantile = THRESHOLD_COVERAGE if bound == "max" else 1.0 - THRESHOLD_COVERAGE
    return float(np.quantile(np.asarray(values, dtype=float), quantile))


def _bound(metric: str) -> str:
    return "min" if "min" in ptdb_tug.PITCH_REFERENCE_THRESHOLDS[metric] else "max"


def _passes(value: float, threshold: float, bound: str) -> bool:
    return value >= threshold if bound == "min" else value <= threshold


def speaker_bootstrap(
    speakers: Sequence[str],
    values: Sequence[float],
    statistic: Callable[[Sequence[float]], float],
    *,
    iterations: int = BOOTSTRAP_ITERATIONS,
    seed: int = BOOTSTRAP_SEED,
) -> tuple[float, float]:
    """Return the 95 % interval of ``statistic`` over rows of speakers resampled by sex.

    Each draw resamples the female and the male speakers with replacement, keeping
    each partition's speaker count, and pools every row of each drawn speaker.
    """
    rng = np.random.default_rng(seed)
    by_speaker: dict[str, list[float]] = {}
    for speaker, value in zip(speakers, values, strict=True):
        by_speaker.setdefault(speaker, []).append(value)
    partitions = [sorted(s for s in by_speaker if s.startswith(sex)) for sex in ("F", "M")]
    draws = []
    for _ in range(iterations):
        pooled: list[float] = []
        for partition in partitions:
            for speaker in rng.choice(partition, size=len(partition), replace=True):
                pooled.extend(by_speaker[str(speaker)])
        draws.append(statistic(pooled))
    low, high = np.quantile(draws, [0.025, 0.975])
    return float(low), float(high)


def thresholds_report(
    rows: Sequence[RowFrames], metrics: Sequence[dict[str, float | int]], iterations: int
) -> list[dict[str, object]]:
    """Re-derive each per-row threshold with a speaker-bootstrap interval and a split check."""
    speakers = [row.speaker_id for row in rows]
    half_a = {s for s in ptdb_tug_rows.SPEAKERS if int(s[1:]) % 2 == 1}
    report: list[dict[str, object]] = []
    for metric, current in ptdb_tug.PITCH_REFERENCE_THRESHOLDS.items():
        bound = _bound(metric)
        values = [float(row[metric]) for row in metrics]
        low, high = speaker_bootstrap(
            speakers, values, partial(derive_threshold, bound=bound), iterations=iterations
        )
        split: dict[str, float] = {}
        pairs = list(zip(speakers, values, strict=True))
        for name, train_on_a in (("odd_to_even", True), ("even_to_odd", False)):
            train = [v for s, v in pairs if (s in half_a) == train_on_a]
            held = [v for s, v in pairs if (s in half_a) != train_on_a]
            threshold = derive_threshold(train, bound)
            split[name] = round(sum(_passes(v, threshold, bound) for v in held) / len(held), 4)
        report.append(
            {
                "metric": metric,
                "bound": bound,
                "current": current[bound],
                "current_pass_rate": round(
                    sum(_passes(v, current[bound], bound) for v in values) / len(values), 4
                ),
                "derived": round(derive_threshold(values, bound), 4),
                "derived_ci95": [round(low, 4), round(high, 4)],
                "held_out_pass_rate": split,
            }
        )
    return report


def continuity(rows: Sequence[RowFrames]) -> dict[str, object]:
    """Compare the gold-standard rows' unscreened metrics with the blessed baseline."""
    name = latest_blessed_baseline("gold-standard")
    if name is None:
        return {"baseline": None}
    results = json.loads((baseline_root("gold-standard") / name / "results.json").read_text())
    blessed = {
        row["entry_id"]: row["result"]["pitch_reference"]["metrics"]
        for row in results
        if row["entry_id"].startswith("ptdb-tug-")
    }
    largest: dict[str, float] = {}
    compared = 0
    for row in rows:
        if row.entry_id not in blessed:
            continue
        compared += 1
        ours = pitch_frame_metrics.pitch_reference_metrics(*_as_metric_args(row, screened=False))
        for metric, value in blessed[row.entry_id].items():
            delta = abs(float(ours[metric]) - float(value))
            largest[metric] = max(largest.get(metric, 0.0), round(delta, 6))
    return {"baseline": name, "rows_compared": compared, "largest_abs_delta": largest}


def build_report(rows: Sequence[RowFrames], iterations: int) -> dict[str, object]:
    """Aggregate scored rows into the study report."""
    report: dict[str, object] = {
        "rows": len(rows),
        "speakers": len({row.speaker_id for row in rows}),
        "screen_relative_disagreement": SCREEN_RELATIVE_DISAGREEMENT,
        "ref_frame_center_s": REF_FRAME_CENTER_S,
        "threshold_coverage": THRESHOLD_COVERAGE,
        "band_metrics": BAND_METRICS,
        "bootstrap_iterations": iterations,
        "egg_f0": egg_f0.egg_f0_parameters(),
        "reference_extraction": ptdb_tug.REFERENCE_EXTRACTION,
        "screening_by_speaker": screening_by_speaker(rows),
        "auxiliary_columns": auxiliary_columns(rows),
        "continuity": continuity(rows),
    }
    for label, screened in (("unscreened", False), ("screened", True)):
        report[label] = {
            "pooled": pooled_metrics(rows, screened),
            "bands": band_table(rows, screened),
            "thresholds": thresholds_report(rows, row_metrics(rows, screened), iterations),
        }
    return report


def save_frames(path: Path, rows: Sequence[RowFrames]) -> None:
    """Write every row's frames to one ``.npz`` so the report can be rebuilt without rescoring."""
    arrays: dict[str, np.ndarray] = {}
    for index, row in enumerate(rows):
        arrays[f"{index}_reference"] = row.reference
        arrays[f"{index}_estimated"] = row.estimated_hz
        arrays[f"{index}_egg"] = row.egg_hz
    meta = [[row.entry_id, row.speaker_id, int(row.gold_standard)] for row in rows]
    np.savez_compressed(path, meta=np.asarray(json.dumps(meta)), **arrays)


def load_frames(path: Path) -> list[RowFrames]:
    """Read rows written by ``save_frames``."""
    data = np.load(path)
    meta = json.loads(str(data["meta"]))
    return [
        RowFrames(
            entry_id=entry_id,
            speaker_id=speaker_id,
            gold_standard=bool(gold),
            reference=data[f"{index}_reference"],
            estimated_hz=data[f"{index}_estimated"],
            egg_hz=data[f"{index}_egg"],
        )
        for index, (entry_id, speaker_id, gold) in enumerate(meta)
    ]


def score_rows(workers: int) -> list[RowFrames]:
    """Download, normalize and score every selected row."""
    manifest = ptdb_tug_rows.expansion_manifest()
    normalized = normalize_manifest(manifest)
    raw = materialize_manifest(manifest)
    jobs = [
        (
            entry.entry_id,
            entry.speaker_id,
            "gold_standard_row" in entry.tags,
            normalized[entry.entry_id],
            raw[entry.entry_id],
        )
        for entry in manifest.entries
    ]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(score_row, jobs, chunksize=4))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--iterations", type=int, default=BOOTSTRAP_ITERATIONS)
    parser.add_argument("--frames", type=Path, default=None, help="Rebuild from a frames.npz.")
    parser.add_argument("--output", type=Path, default=None, help="Run directory to write.")
    args = parser.parse_args()
    git = git_metadata()
    output = (
        args.output or ARTIFACTS_DIR / "ptdb-expansion" / f"{timestamp_slug()}-{git['short_sha']}"
    )
    output.mkdir(parents=True, exist_ok=True)
    rows = load_frames(args.frames) if args.frames else score_rows(args.workers)
    if args.frames is None:
        save_frames(output / "frames.npz", rows)
    report = build_report(rows, args.iterations)
    report["git"] = git
    write_json(output / "report.json", report)
    (output / "report.md").write_text(render_markdown(report))
    print(output)


if __name__ == "__main__":
    main()
