"""Checks of the resonance scale on held-out speech with known changes.

Material: each held-out speaker's first run of 8 utterances (``heldout.py``). A condition
names one recording made from a run: ``original``, a WORLD resynthesis (``formant:<ratio>``,
``f0:<factor>``, ``aperiodicity:<gain dB>``), added noise (``snr:<dB>``) or a channel
(``lowpass:<Hz>``, ``narrowband:<Hz>``); ``content`` names the restricted-frame fits of the
original. Each recording is measured the way the analyzer measures it: preprocessed, an
adaptive pitch track, ``measure_resonance_scale`` on that track and ``estimate_snr_db`` on its
voiced frames. One speaker is one process-pool job; each speaker's condition is cached as
JSON under ``CHECKS_DIR/<analysis method key>/``, so a rerun measures only what is missing and
a change of method versions or packaged templates starts afresh. The checks and their
summaries are described in ``benchmarks/RESONANCE_SCALE_CHECKS.md``.
"""

from __future__ import annotations

import argparse
import json
import os
import zlib
from collections import Counter
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any
from urllib.parse import quote

import numpy as np
import parselmouth
from scipy import signal

from benchmarks.no_change import analysis_method_key
from benchmarks.reporting import environment_metadata, git_metadata, now_utc, write_json
from benchmarks.resonance_scale.checks_report import (
    BASELINE,
    curve_shapes,
    render_markdown,
    summarize,
)
from benchmarks.resonance_scale.reference import (
    F_HI_HZ,
    HOP_S,
    MAX_HARMONICS,
    MAX_SHIFT,
    MIN_FRAMES,
    HarmonicFrames,
    estimate_shift,
    fit_resonance_scale,
    frame_costs,
    packaged_templates,
    voiced_harmonic_frames,
)
from benchmarks.transfer import hash_file
from benchmarks.validation.world_resynth import (
    require_pyworld,
    world_analysis,
    world_synthesis,
)
from vocal_analyzer.benchmark_reader.paths import ARTIFACTS_DIR, CACHE_DIR
from vocal_analyzer.engine.analyzer import AnalysisConfig
from vocal_analyzer.engine.audio import preprocess_audio
from vocal_analyzer.engine.pitch import extract_pitch_frame_track, summarize_pitch_frame_track
from vocal_analyzer.engine.quality import estimate_snr_db
from vocal_analyzer.engine.resonance_scale import measure_resonance_scale
from vocal_analyzer.models.resonance_scale import ResonanceScaleResult

CHECKS_DIR = CACHE_DIR / "resonance_scale" / "checks-v4"
OUTPUT_DIR = ARTIFACTS_DIR / "resonance-scale" / "checks"
GROUPS_JSON = ARTIFACTS_DIR / "resonance-scale" / "heldout-groups.json"
RUN_STRATUM_SUFFIX = "_k8"

FORMANT_RATIOS = (0.80, 0.90, 0.95, 1.00, 1.05, 1.10, 1.20)
F0_FACTORS = (0.5, 0.75, 1.5, 2.0)
APERIODICITY_GAINS_DB = (10, 20)
SNRS_DB = (30, 20, 10)
LOWPASS_HZ = (4000, 3400)
NARROWBAND_HZ = 8000
LOWPASS_ORDER = 8
HIGH_BAND_HZ = (3600.0, F_HI_HZ)
MID_BAND_HZ = (1000.0, 3400.0)
CONTENT_MS = (1, 2, 4, 8, 16, 32)
CONTENT_DRAWS = 12

_NOISE = tuple(f"snr:{snr}" for snr in SNRS_DB)
CHECKS: dict[str, tuple[str, ...]] = {
    "formant": ("original", *(f"formant:{r:.2f}" for r in FORMANT_RATIOS)),
    "pitch": (BASELINE, *(f"f0:{f}" for f in F0_FACTORS)),
    "breathy": (BASELINE, *(f"aperiodicity:{g}" for g in APERIODICITY_GAINS_DB)),
    "noise": ("original", *_NOISE),
    "channel": (
        "original",
        *(f"lowpass:{hz}" for hz in LOWPASS_HZ),
        f"narrowband:{NARROWBAND_HZ}",
        *_NOISE,
    ),
    "content": ("content",),
}
_WORLD_KINDS = ("formant", "f0", "aperiodicity")


def warp_envelope(envelope: np.ndarray, ratio: float) -> np.ndarray:
    """A spectral envelope [T, F] on F equally spaced bins from 0 Hz, resampled along
    frequency so a peak at f moves to ``ratio``·f. Interpolation is linear in log power; for
    a ratio below 1, frequencies that read past the top bin hold the top bin's value."""
    bins = envelope.shape[1]
    position = np.arange(bins) / ratio
    base = np.clip(np.floor(position).astype(int), 0, bins - 2)
    frac = np.clip(position - base, 0.0, 1.0)
    log = np.log(envelope)
    return np.exp(log[:, base] * (1.0 - frac) + log[:, base + 1] * frac)


def raise_aperiodicity(aperiodicity: np.ndarray, gain_db: float) -> np.ndarray:
    """D4C aperiodicity multiplied by 10^(gain/20) and capped at 1 (all noise)."""
    return np.minimum(aperiodicity * 10.0 ** (gain_db / 20.0), 1.0)


def add_noise(samples: np.ndarray, snr_db: float, rng: np.random.Generator) -> np.ndarray:
    """``samples`` plus white Gaussian noise at ``snr_db`` below their mean power."""
    noise = rng.normal(size=len(samples))
    noise *= np.sqrt(np.mean(samples**2) / np.mean(noise**2)) / 10.0 ** (snr_db / 20.0)
    return samples + noise


def lowpass(samples: np.ndarray, rate: float, cutoff_hz: float) -> np.ndarray:
    """A causal Butterworth low-pass of order ``LOWPASS_ORDER``."""
    sos = signal.butter(LOWPASS_ORDER, cutoff_hz, fs=rate, output="sos")
    return np.asarray(signal.sosfilt(sos, samples))


def contiguous_segments(
    n_frames: int, segments: int, total: int, rng: np.random.Generator
) -> np.ndarray:
    """Sorted indices of ``segments`` disjoint runs of consecutive frames out of
    ``n_frames``, lengths as equal as possible and summing to ``total``, placed at random."""
    lengths = np.full(segments, total // segments)
    lengths[: total % segments] += 1
    gaps = np.sort(rng.integers(0, n_frames - total + 1, segments))
    starts = gaps + np.concatenate(([0], np.cumsum(lengths)[:-1]))
    return np.concatenate([np.arange(s, s + n) for s, n in zip(starts, lengths, strict=True)])


def high_band_db(frames: HarmonicFrames) -> float | None:
    """Median over frames of the mean level of harmonics in ``HIGH_BAND_HZ`` minus the mean
    level of those in ``MID_BAND_HZ``, in dB; frames lacking either band are left out."""
    fk = frames.f0_hz[:, None] * np.arange(1, MAX_HARMONICS + 1)

    def band(lo: float, hi: float) -> np.ndarray:
        inside = frames.mask & (fk >= lo) & (fk <= hi)
        count = inside.sum(1)
        total = np.where(inside, frames.level_db, 0.0).sum(1)
        return np.divide(total, count, out=np.full(len(count), np.nan), where=count > 0)

    difference = band(*HIGH_BAND_HZ) - band(*MID_BAND_HZ)
    difference = difference[np.isfinite(difference)]
    return round(float(np.median(difference)), 2) if len(difference) else None


def _scale_fields(result: ResonanceScaleResult | str) -> dict[str, Any]:
    if isinstance(result, str):
        return {"withheld": result}
    return {
        "scale": result.scale,
        "low": result.interval_low,
        "high": result.interval_high,
        "fit_rms_db": result.fit_rms_db,
        "variety": result.template_variety,
        "voiced_s": result.voiced_s,
    }


def curve_fields(cost: np.ndarray) -> dict[str, Any]:
    """The cost at each of ``SHIFTS`` summed over the frames of ``frame_costs`` as the engine
    sums it, so the margin of the stored curve is the one the engine decided on, and the
    number of frames."""
    return {"cost_curve": [float(c) for c in cost.sum(0)], "frames": len(cost)}


def measure(sound: parselmouth.Sound) -> dict[str, Any]:
    """The scale, the saved SNR estimate, the median F0 and the high-band level of a sound,
    and, when it has ``MIN_FRAMES`` usable frames, its cost curve (``curve_fields``; also
    when the scale is withheld). When the engine withholds the scale for a competing minimum,
    ``unruled`` holds the fit with that rule off."""
    sound = preprocess_audio(sound)
    track = extract_pitch_frame_track(sound)
    pitch, voiced = summarize_pitch_frame_track(track)
    frames, voiced_s = voiced_harmonic_frames(sound, track)
    record: dict[str, Any] = {
        "snr_db": estimate_snr_db(sound, voiced.voiced_times),
        "median_f0_hz": pitch.median,
        "high_band_db": high_band_db(frames),
    }
    if len(frames) >= MIN_FRAMES:
        cost, _ = frame_costs(frames, packaged_templates())
        record |= curve_fields(cost)
    fitted = measure_resonance_scale(sound, track)
    if fitted == "competing_scale_minimum":
        record["unruled"] = _scale_fields(
            fit_resonance_scale(frames, packaged_templates(), voiced_s=voiced_s, min_margin=0.0)
        )
    return record | _scale_fields(fitted)


def condition_sound(name: str, run: Path, seed: int) -> tuple[parselmouth.Sound, dict[str, Any]]:
    """The recording a condition names, and what is known about it by construction."""
    kind, _, value = name.partition(":")
    original = preprocess_audio(parselmouth.Sound(str(run)))
    samples, rate = original.values[0], original.sampling_frequency
    if kind == "original":
        return original, {}
    if kind == "snr":
        noisy = add_noise(samples, float(value), np.random.default_rng(seed))
        return parselmouth.Sound(noisy, rate), {}
    if kind == "lowpass":
        return parselmouth.Sound(lowpass(samples, rate, float(value)), rate), {}
    if kind == "narrowband":
        return original.resample(float(value)).resample(rate), {}
    if kind not in _WORLD_KINDS:
        raise ValueError(f"Unknown condition {name!r}")
    f0, _times, envelope, aperiodicity = world_analysis(str(run), hash_file(run, "sha256"))
    if kind == "formant":
        envelope = warp_envelope(envelope, float(value))
    elif kind == "f0":
        f0 = f0 * float(value)
    else:
        aperiodicity = raise_aperiodicity(aperiodicity, float(value))
    imposed = round(float(np.median(f0[f0 > 0])), 1)
    return world_synthesis(f0, envelope, aperiodicity), {"imposed_median_f0_hz": imposed}


def _engine_fit(frames: HarmonicFrames, index: np.ndarray) -> ResonanceScaleResult | str:
    """The engine's fit of the frames ``index``."""
    subset = HarmonicFrames(frames.f0_hz[index], frames.level_db[index], frames.mask[index])
    return fit_resonance_scale(subset, packaged_templates(), voiced_s=len(index) * HOP_S)


def content_record(run: Path, seed: int) -> dict[str, Any]:
    """Fits restricted to the frames whose best template at the full fit is among m drawn
    templates, with two controls of the same frame count: m contiguous segments and frames
    drawn at random."""
    sound = preprocess_audio(parselmouth.Sound(str(run)))
    frames, _ = voiced_harmonic_frames(sound, extract_pitch_frame_track(sound), max_frames=None)
    every = np.arange(len(frames))
    full = _engine_fit(frames, every)
    if isinstance(full, str):
        return {"full": _scale_fields(full), "draws": []}
    cost, best = frame_costs(frames, packaged_templates())
    assigned = best[:, round(estimate_shift(cost.sum(0))) + MAX_SHIFT]
    used = np.unique(assigned)
    rng = np.random.default_rng(seed)
    draws = []
    for m in CONTENT_MS:
        for _ in range(CONTENT_DRAWS):
            chosen = rng.choice(used, size=min(m, len(used)), replace=False)
            index = np.flatnonzero(np.isin(assigned, chosen))
            row: dict[str, Any] = {"m": m, "frames": len(index)}
            row["restricted"] = _scale_fields(_engine_fit(frames, index))
            if "scale" in row["restricted"]:
                segments = contiguous_segments(len(frames), m, len(index), rng)
                row["contiguous"] = _scale_fields(_engine_fit(frames, segments))
                drawn = np.sort(rng.choice(every, size=len(index), replace=False))
                row["random"] = _scale_fields(_engine_fit(frames, drawn))
            draws.append(row)
    return {"full": _scale_fields(full), "frames": len(frames), "draws": draws}


def speaker_job(job: tuple[str, str, tuple[str, ...], str]) -> dict[str, Any]:
    """Every named condition of one speaker's run, measuring only what is not cached. A cached
    reading is named by the speaker (percent-encoded, so two names never share a key), the
    file's stem and the start of its SHA-256, so a file whose content changes is measured
    again."""
    speaker, run_text, names, cache_dir = job
    run = Path(run_text)
    encoded = quote(speaker, safe="").replace("-", "%2D")
    stem = f"{encoded}-{run.stem}-{hash_file(run, 'sha256')[:12]}"
    out = {}
    for name in names:
        target = Path(cache_dir) / f"{stem}-{name.replace(':', '_')}.json"
        if not target.exists():
            seed = zlib.crc32(f"{speaker}/{name}".encode())
            if name == "content":
                record = content_record(run, seed)
            else:
                sound, known = condition_sound(name, run, seed)
                record = measure(sound) | known
            target.parent.mkdir(parents=True, exist_ok=True)
            partial = target.with_suffix(f".{os.getpid()}.tmp")
            partial.write_text(json.dumps(record))
            partial.replace(target)
        out[name] = json.loads(target.read_text())
    world_analysis.cache_clear()
    return out


def first_runs(groups_json: Path) -> list[tuple[str, str]]:
    """(speaker, first 8-utterance run) per held-out speaker, in speaker order."""
    strata = json.loads(groups_json.read_text())["strata"]
    stratum = next(s for s in strata if s["name"].endswith(RUN_STRATUM_SUFFIX))
    return sorted((g["speaker_id"], g["members"][0]) for g in stratum["groups"])


def recording_runs(paths: Sequence[Path]) -> list[tuple[str, str]]:
    """(name, WAV file) for every file in ``paths``, each a WAV file or a directory searched
    recursively for ``*.wav``, in name order. A file is named after its parent directory, with
    ``/`` and its stem added when two files have parents of that name."""
    files = set()
    for path in paths:
        if path.is_dir():
            files.update(p.resolve() for p in path.rglob("*.wav"))
        elif path.is_file():
            files.add(path.resolve())
        else:
            raise ValueError(f"{path} is neither a file nor a directory")
    parents = Counter(f.parent.name for f in files)
    named = [
        (f.parent.name if parents[f.parent.name] == 1 else f"{f.parent.name}/{f.stem}", str(f))
        for f in files
    ]
    clashes = sorted(n for n, count in Counter(n for n, _ in named).items() if count > 1)
    if clashes:
        raise ValueError(f"several recordings are named {clashes}; run them separately")
    return sorted(named)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--groups", type=Path, default=GROUPS_JSON)
    parser.add_argument(
        "--recordings",
        type=Path,
        nargs="+",
        help="WAV files or directories searched for *.wav, measured in place of the groups.",
    )
    parser.add_argument(
        "--output-dir", type=Path, help=f"Default {OUTPUT_DIR}; required with --recordings."
    )
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--speakers", type=int, help="Only the first N speakers (a smoke run).")
    parser.add_argument("--checks", default=",".join(CHECKS), help="Comma-separated subset.")
    args = parser.parse_args(argv)
    checks = args.checks.split(",")
    unknown = sorted(set(checks) - set(CHECKS))
    if unknown:
        parser.error(f"unknown checks {unknown}; choose from {sorted(CHECKS)}")
    if set(checks) & {"formant", "pitch", "breathy"}:
        require_pyworld()
    if args.recordings:
        if args.output_dir is None:
            parser.error("--output-dir is required with --recordings")
        try:
            runs = recording_runs(args.recordings)[: args.speakers]
        except ValueError as error:
            parser.error(str(error))
        material = f"{len(runs)} recordings, each file whole."
        source: dict[str, Any] = {"recordings": [str(p) for p in args.recordings]}
    else:
        runs = first_runs(args.groups)[: args.speakers]
        material = f"{len(runs)} speakers, the first 8-utterance run of each."
        source = {"groups": str(args.groups)}
    output_dir = args.output_dir or OUTPUT_DIR
    names = tuple(dict.fromkeys(name for check in checks for name in CHECKS[check]))
    method_key = analysis_method_key(AnalysisConfig())
    cache_dir = str(CHECKS_DIR / method_key)
    jobs = [(speaker, run, names, cache_dir) for speaker, run in runs]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        results = dict(zip((s for s, _ in runs), pool.map(speaker_job, jobs), strict=True))
    summary = summarize(results, checks)
    metadata = {
        "generated_at": now_utc().isoformat(),
        "git": git_metadata(),
        "environment": environment_metadata(),
        "analysis_method_key": method_key,
        **source,
        "speakers": len(runs),
        "checks": checks,
    }
    write_json(
        output_dir / "checks.json",
        {
            "metadata": metadata,
            "summary": summary,
            "curves": curve_shapes(results),
            "speakers": results,
        },
    )
    markdown = render_markdown(summary, material=material)
    (output_dir / "checks.md").write_text(markdown + "\n")
    print(markdown)


if __name__ == "__main__":
    main()
