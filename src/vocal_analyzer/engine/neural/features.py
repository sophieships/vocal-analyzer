"""Kaldi-style log-mel Fbank features for neural speaker embeddings.

Pure-numpy implementation mirroring the canonical
``torchaudio.compliance.kaldi.fbank`` / Kaldi ``compute-fbank-feats``
configuration WeSpeaker's VoxCeleb ResNet34 checkpoint was trained
against: 25 ms / 10 ms frames at 16 kHz, and — following Kaldi's
per-frame ``ProcessWindow`` order — per-frame DC-offset removal, then
per-frame pre-emphasis (0.97), then a Povey window (``hann**0.85``),
then power spectrum, 80 triangular mel filters between 20 Hz and
7600 Hz, natural log with a floor, and per-utterance mean subtraction.

Kaldi applies DC removal and pre-emphasis **inside each frame** (not
once over the whole signal) and windows with Povey rather than Hamming;
matching that order keeps the fbank on the training distribution the
ONNX checkpoint expects (issue #431).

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
    """Hz → mel using the HTK formula (``1127·ln(1 + hz/700)``).

    This is the mel scale Kaldi's fbank uses; despite the ``700``/``1000``
    constants it shares with Slaney, the natural-log (rather than piecewise
    linear/log) form is HTK's, matching ``torchaudio.compliance.kaldi``.
    """
    return 1127.0 * np.log(1.0 + hz / 700.0)


def _mel_to_hz(mel: np.ndarray) -> np.ndarray:
    return 700.0 * (np.exp(mel / 1127.0) - 1.0)


def _next_power_of_two(n: int) -> int:
    return 1 << (n - 1).bit_length()


def _povey_window(frame_size: int) -> np.ndarray:
    """Return Kaldi's Povey window: a Hann window raised to the 0.85 power.

    Kaldi defines it as ``(0.5 - 0.5·cos(2πi/(N-1)))**0.85`` — a Hamming-like
    taper that, unlike Hamming, decays to exactly zero at both edges.
    ``np.hanning`` supplies the ``0.5 - 0.5·cos(2πi/(N-1))`` factor.
    """
    return np.power(np.hanning(frame_size), 0.85)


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

    n_frames = 1 + (len(samples) - frame_size) // hop_size
    # copy() because every step below scales the frames in-place; the stride
    # view aliases the same memory across overlapping frames.
    frames = np.lib.stride_tricks.as_strided(
        samples,
        shape=(n_frames, frame_size),
        strides=(hop_size * samples.itemsize, samples.itemsize),
    ).copy()

    # Kaldi ProcessWindow order, applied per frame (feature-window.cc):
    #   1. remove the DC offset (subtract the frame mean),
    #   2. pre-emphasise: y[n] = x[n] - 0.97·x[n-1] with y[0] = x[0]·(1-0.97)
    #      (Kaldi processes the frame high index → low, so every tap reads the
    #      *original* neighbour; a straight vectorised diff reproduces that),
    #   3. multiply by the Povey window (``hann**0.85``, zero at the edges).
    # Doing DC removal and pre-emphasis inside each frame — rather than once
    # over the whole signal — is what keeps the features on the checkpoint's
    # training distribution (issue #431).
    frames -= frames.mean(axis=1, keepdims=True)
    preemphasized = np.empty_like(frames)
    preemphasized[:, 0] = frames[:, 0] * (1.0 - _PRE_EMPHASIS)
    preemphasized[:, 1:] = frames[:, 1:] - _PRE_EMPHASIS * frames[:, :-1]
    preemphasized *= _povey_window(frame_size)

    power_spectrum = np.square(np.abs(np.fft.rfft(preemphasized, n=n_fft, axis=1)))
    filterbank = _mel_filterbank(n_mels, n_fft, sample_rate_hz, fmin_hz, fmax_hz)
    log_fbank = np.log(np.maximum(power_spectrum @ filterbank, _LOG_FLOOR))
    # Per-utterance mean subtraction (CMVN) — matches WeSpeaker's
    # inference-time normalisation.
    log_fbank -= log_fbank.mean(axis=0, keepdims=True)
    return cast(np.ndarray, log_fbank.astype(np.float32))


__all__ = ["compute_fbank_features"]
