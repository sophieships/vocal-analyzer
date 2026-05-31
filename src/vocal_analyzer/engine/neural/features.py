"""Kaldi-style log-mel Fbank features for neural speaker embeddings.

Pure-numpy implementation mirroring the canonical
``torchaudio.compliance.kaldi.fbank`` configuration WeSpeaker's
VoxCeleb ResNet34 checkpoint was trained against: 25 ms / 10 ms
Hamming-windowed frames at 16 kHz, pre-emphasis 0.97, power
spectrum, 80 triangular mel filters between 20 Hz and 7600 Hz,
natural log with a floor, and per-utterance mean subtraction.

This module is import-safe without ``onnxruntime``; it returns a
plain numpy array that the embedding helper feeds into an ONNX
session.
"""

from __future__ import annotations

from typing import Final, cast

import numpy as np

_PRE_EMPHASIS: Final[float] = 0.97
_LOG_FLOOR: Final[float] = 1e-10


def _hz_to_mel(hz: np.ndarray) -> np.ndarray:
    """Hz → mel, Slaney formula used by Kaldi fbank."""
    return 1127.0 * np.log(1.0 + hz / 700.0)


def _mel_to_hz(mel: np.ndarray) -> np.ndarray:
    return 700.0 * (np.exp(mel / 1127.0) - 1.0)


def _next_power_of_two(n: int) -> int:
    return 1 << (n - 1).bit_length()


def _mel_filterbank(
    n_mels: int,
    n_fft: int,
    sample_rate_hz: int,
    fmin_hz: float,
    fmax_hz: float,
) -> np.ndarray:
    """Return a ``(n_fft//2 + 1, n_mels)`` triangular filterbank matrix."""
    fft_freqs = np.linspace(0.0, sample_rate_hz / 2.0, n_fft // 2 + 1)
    mel_edges = np.linspace(
        _hz_to_mel(np.array([fmin_hz]))[0],
        _hz_to_mel(np.array([fmax_hz]))[0],
        n_mels + 2,
    )
    hz_edges = _mel_to_hz(mel_edges)
    filters = np.zeros((fft_freqs.shape[0], n_mels), dtype=np.float64)
    for i in range(n_mels):
        left, center, right = hz_edges[i], hz_edges[i + 1], hz_edges[i + 2]
        rising = (fft_freqs - left) / (center - left)
        falling = (right - fft_freqs) / (right - center)
        filters[:, i] = np.maximum(0.0, np.minimum(rising, falling))
    return filters


def compute_fbank_features(
    samples: np.ndarray,
    sample_rate_hz: int,
    *,
    n_mels: int = 80,
    frame_length_s: float = 0.025,
    frame_shift_s: float = 0.010,
    fmin_hz: float = 20.0,
    fmax_hz: float = 7600.0,
) -> np.ndarray:
    """Return Kaldi-style log-mel Fbank features as ``float32``.

    Output shape is ``(n_frames, n_mels)``. Matches the fbank
    configuration WeSpeaker's ``voxceleb_resnet34_LM`` checkpoint was
    trained with. An input shorter than one frame returns an empty
    ``(0, n_mels)`` array; callers are responsible for deciding
    whether that is too short to embed.

    Args:
        samples: Mono audio, 1-D. Non-finite samples are dropped.
        sample_rate_hz: Sample rate. Must exceed ``2 * fmax_hz`` to
            avoid aliasing the top filterbank edge.
        n_mels: Number of triangular mel filters.
        frame_length_s: Frame duration in seconds.
        frame_shift_s: Hop duration in seconds.
        fmin_hz: Lower edge of the mel filterbank.
        fmax_hz: Upper edge of the mel filterbank.
    """
    if sample_rate_hz <= 2 * fmax_hz:
        raise ValueError(
            f"sample_rate_hz={sample_rate_hz} must exceed 2·fmax_hz="
            f"{2 * fmax_hz} to avoid aliasing the upper filterbank edge"
        )
    samples = np.asarray(samples, dtype=np.float64)
    if samples.ndim != 1:
        raise ValueError("samples must be 1-D mono")
    samples = samples[np.isfinite(samples)]

    frame_size = round(frame_length_s * sample_rate_hz)
    hop_size = round(frame_shift_s * sample_rate_hz)
    if frame_size <= 0 or hop_size <= 0:
        raise ValueError("frame_length_s and frame_shift_s must be positive")
    n_fft = _next_power_of_two(frame_size)

    if len(samples) < frame_size:
        return np.zeros((0, n_mels), dtype=np.float32)

    # Pre-emphasis: y[n] = x[n] - 0.97·x[n-1]; first sample passes through
    # so the pre-emphasised signal has the same length as the input.
    preemphasized = np.empty_like(samples)
    preemphasized[0] = samples[0]
    preemphasized[1:] = samples[1:] - _PRE_EMPHASIS * samples[:-1]

    n_frames = 1 + (len(preemphasized) - frame_size) // hop_size
    # copy() because we scale the view in-place with the Hamming window;
    # the stride view aliases the same memory across overlapping frames.
    frames = np.lib.stride_tricks.as_strided(
        preemphasized,
        shape=(n_frames, frame_size),
        strides=(hop_size * preemphasized.itemsize, preemphasized.itemsize),
    ).copy()
    frames *= np.hamming(frame_size)

    power_spectrum = np.square(np.abs(np.fft.rfft(frames, n=n_fft, axis=1)))
    filterbank = _mel_filterbank(n_mels, n_fft, sample_rate_hz, fmin_hz, fmax_hz)
    log_fbank = np.log(np.maximum(power_spectrum @ filterbank, _LOG_FLOOR))
    # Per-utterance mean subtraction (CMVN) — matches WeSpeaker's
    # inference-time normalisation.
    log_fbank -= log_fbank.mean(axis=0, keepdims=True)
    return cast(np.ndarray, log_fbank.astype(np.float32))


__all__ = ["compute_fbank_features"]
