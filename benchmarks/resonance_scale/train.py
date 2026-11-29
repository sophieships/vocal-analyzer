"""Train the resonance scale templates and write them as the engine's packaged artifact.

    uv run python -m benchmarks.resonance_scale.train --workers 6

The defaults are the packaged set's recipe: LibriSpeech dev-clean, 8,000 frames drawn
from each of its 40 speakers, 64 templates, 20 iterations, seed 0. The trained model
(templates and speaker shifts) is also saved under ``ARTIFACTS_DIR/resonance-scale/``.

Training is speaker-normalized. Templates start as k-means centers of the detrended
envelopes. Each iteration computes every frame's best-template cost at every whole-bin
shift with the engine's ``frame_costs``; from the third iteration on, each speaker's
shift is the arg-min of its summed cost, centered so the shifts average zero. Each frame
is assigned the best template at its speaker's shift, and two update steps average the
frames' levels, with their fitted gain and tilt removed, onto the unshifted grid.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
from pathlib import Path

import numpy as np
from scipy.cluster.vq import kmeans2

from benchmarks.resonance_scale.corpus import ARCHIVES
from benchmarks.resonance_scale.export import PACKAGED_PATH, artifact_text
from benchmarks.resonance_scale.frames import speaker_frames
from vocal_analyzer.benchmark_reader.paths import ARTIFACTS_DIR
from vocal_analyzer.engine.resonance_scale import (
    DU,
    F_HI_HZ,
    F_LO_HZ,
    MAX_HARMONICS,
    MAX_SHIFT,
    N_BINS,
    SHIFTS,
    U0,
    HarmonicFrames,
    estimate_shift,
    frame_costs,
)

GRID_U = U0 + DU * np.arange(N_BINS)
SMOOTHING_BINS = 2.0


def _log_frequencies(frames: HarmonicFrames) -> np.ndarray:
    """Natural log of each harmonic's frequency [T, MAX_HARMONICS], 0 outside the band."""
    harmonic = np.arange(1, MAX_HARMONICS + 1)[None, :]
    return np.where(frames.mask, np.log(frames.f0_hz[:, None] * harmonic), 0.0)


def _gain_tilt_basis(u: np.ndarray, mask: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Per frame, orthonormal gain and tilt vectors over the harmonics in the band."""
    m = mask.astype(np.float64)
    n = m.sum(1, keepdims=True)
    gain = m / np.sqrt(n)
    centered = (u - (u * m).sum(1, keepdims=True) / n) * m
    tilt = centered / np.sqrt((centered**2).sum(1, keepdims=True))
    return gain, tilt


def _gain_tilt_part(v: np.ndarray, gain: np.ndarray, tilt: np.ndarray) -> np.ndarray:
    return gain * (v * gain).sum(-1, keepdims=True) + tilt * (v * tilt).sum(-1, keepdims=True)


def grid_envelopes(frames: HarmonicFrames, shift_bins: np.ndarray) -> np.ndarray:
    """Each frame's levels with gain and tilt removed, interpolated onto the grid after
    undoing a shift in bins: [T, N_BINS]."""
    u = _log_frequencies(frames)
    gain, tilt = _gain_tilt_basis(u, frames.mask)
    levels = frames.level_db * frames.mask
    detrended = levels - _gain_tilt_part(levels, gain, tilt)
    out = np.empty((len(frames), N_BINS), dtype=np.float32)
    for t, m in enumerate(frames.mask):
        out[t] = np.interp(GRID_U, u[t, m] - shift_bins[t] * DU, detrended[t, m])
    return out


def update_templates(
    frames: HarmonicFrames, assign: np.ndarray, shift_bins: np.ndarray, templates: np.ndarray
) -> np.ndarray:
    """One update: remove each frame's least-squares gain and tilt against its assigned
    template, average the levels onto the unshifted grid by linear-interpolation weights,
    keep a bin's old value where it has no evidence, and smooth along frequency with a
    Gaussian of ``SMOOTHING_BINS`` bins weighted by the evidence."""
    count = templates.shape[0]
    u = _log_frequencies(frames)
    position = (u - U0) / DU - shift_bins[:, None]
    base = np.clip(np.floor(position).astype(int), 0, N_BINS - 2)
    frac = position - base
    mask = frames.mask
    rows = assign[:, None]
    current = (templates[rows, base] * (1 - frac) + templates[rows, base + 1] * frac) * mask
    gain, tilt = _gain_tilt_basis(u, mask)
    levels = frames.level_db * mask
    target = (levels - _gain_tilt_part(levels - current, gain, tilt)) * mask
    num = np.zeros((count, N_BINS))
    den = np.zeros((count, N_BINS))
    k = np.broadcast_to(rows, base.shape)[mask]
    b, f, y = base[mask], frac[mask], target[mask]
    np.add.at(num, (k, b), (1 - f) * y)
    np.add.at(den, (k, b), 1 - f)
    np.add.at(num, (k, b + 1), f * y)
    np.add.at(den, (k, b + 1), f)
    averaged = np.where(den > 1e-3, num / np.maximum(den, 1e-3), templates)
    kernel = np.exp(-0.5 * (np.arange(-6, 7) / SMOOTHING_BINS) ** 2)
    weight = den + 1e-2
    smoothed = [
        np.convolve(averaged[i] * weight[i], kernel, "same")
        / np.convolve(weight[i], kernel, "same")
        for i in range(count)
    ]
    return np.array(smoothed, dtype=np.float32)


def train(
    frames: HarmonicFrames,
    speaker: np.ndarray,
    *,
    templates: int,
    iterations: int,
    seed: int,
    log: Callable[[str], None] = print,
) -> tuple[np.ndarray, np.ndarray]:
    """Templates [templates, N_BINS] in dB and the shift in bins of each speaker in
    ``np.unique(speaker)`` order."""
    rng = np.random.default_rng(seed)
    envelopes = grid_envelopes(frames, np.zeros(len(frames)))
    lo = int((np.log(F_LO_HZ * 1.2) - U0) / DU)
    hi = int((np.log(F_HI_HZ / 1.2) - U0) / DU)
    _, assign = kmeans2(envelopes[:, lo:hi], templates, minit="++", seed=int(rng.integers(1 << 30)))
    mu = np.zeros((templates, N_BINS), dtype=np.float32)
    for i in range(templates):
        if (assign == i).any():
            mu[i] = envelopes[assign == i].mean(0)
    speakers, index = np.unique(speaker, return_inverse=True)
    shifts = np.zeros(len(speakers))
    frame = np.arange(len(frames))
    for iteration in range(iterations):
        cost, best = frame_costs(frames, mu)
        if iteration >= 2:
            shifts = np.array(
                [estimate_shift(cost[index == i].sum(0)) for i in range(len(speakers))]
            )
            shifts -= shifts.mean()
        per_frame = shifts[index]
        column = np.clip(np.round(per_frame).astype(int) + MAX_SHIFT, 0, len(SHIFTS) - 1)
        assign = best[frame, column].astype(int)
        rms = float(np.sqrt(cost[frame, column].mean()))
        for _ in range(2):
            mu = update_templates(frames, assign, per_frame, mu)
        spread = np.std(shifts) * DU * 100
        used = len(np.unique(assign))
        log(
            f"iteration {iteration}: rms {rms:.2f} dB, speaker shift SD {spread:.1f} %, "
            f"templates used {used}/{templates}"
        )
    return mu, shifts


def draw_frames(
    by_speaker: dict[str, HarmonicFrames], per_speaker: int, seed: int
) -> tuple[HarmonicFrames, np.ndarray]:
    """At most ``per_speaker`` frames of each speaker, drawn without replacement and kept
    in time order, and the speaker of each frame."""
    rng = np.random.default_rng(seed)
    parts, speaker = [], []
    for name, frames in by_speaker.items():
        pick = np.arange(len(frames))
        if len(frames) > per_speaker:
            pick = np.sort(rng.choice(len(frames), per_speaker, replace=False))
        parts.append(HarmonicFrames(frames.f0_hz[pick], frames.level_db[pick], frames.mask[pick]))
        speaker.append(np.full(len(pick), name))
    joined = HarmonicFrames(
        *(np.concatenate([getattr(p, n) for p in parts]) for n in ("f0_hz", "level_db", "mask"))
    )
    return joined, np.concatenate(speaker)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--split", default="dev-clean", choices=["dev-clean", "test-clean"])
    parser.add_argument("--frames-per-speaker", type=int, default=8000)
    parser.add_argument("--templates", type=int, default=64)
    parser.add_argument("--iterations", type=int, default=20)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--out", type=Path, default=PACKAGED_PATH, help="Artifact JSON path.")
    args = parser.parse_args(argv)
    by_speaker = {s: f.frames for s, f in speaker_frames(args.split, workers=args.workers).items()}
    frames, speaker = draw_frames(by_speaker, args.frames_per_speaker, args.seed)
    print(f"{len(frames)} frames from {len(by_speaker)} speakers", flush=True)
    mu, shifts = train(
        frames,
        speaker,
        templates=args.templates,
        iterations=args.iterations,
        seed=args.seed,
        log=lambda line: print(line, flush=True),
    )
    model = ARTIFACTS_DIR / "resonance-scale" / f"templates-{args.split}-k{args.templates}.npz"
    model.parent.mkdir(parents=True, exist_ok=True)
    np.savez(model, mu=mu, shifts=shifts, speakers=np.unique(speaker))
    provenance = {
        "corpus": f"LibriSpeech {args.split}",
        "license": ARCHIVES[f"librispeech_{args.split.replace('-', '_')}"].license_spdx,
        "speakers": len(by_speaker),
        "frames": len(frames),
        "iterations": args.iterations,
        "seed": args.seed,
        "trainer": "python -m benchmarks.resonance_scale.train",
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(artifact_text(mu, provenance))
    print(f"wrote {args.out} and {model}")


if __name__ == "__main__":
    main()
