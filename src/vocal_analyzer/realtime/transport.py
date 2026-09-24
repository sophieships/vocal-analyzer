"""Shared PCM validation and transport health for realtime adapters."""
from __future__ import annotations

import numpy as np

from vocal_analyzer.realtime.models import RealtimeReasonCode


def decode_pcm_frame(
    frame: bytes | memoryview, *, channel_count: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Decode interleaved little-endian float32 PCM once.

    Returns ``(interleaved, mono)``: the interleaved array preserves the source
    channel layout for the recorder, while ``mono`` is the downmix the realtime
    analyzer consumes. Decoding both from a single ``frombuffer``/finiteness
    pass avoids decoding each frame twice on the WebSocket hot path.

    For ``channel_count == 1`` the two results are the same read-only view over
    the source frame buffer (no copy), so callers must treat ``mono`` as
    read-only and must not mutate it in place. For multi-channel input ``mono``
    is a fresh writable array.
    """
    if not frame:
        raise ValueError("audio frame must not be empty")
    if len(frame) % np.dtype("<f4").itemsize:
        raise ValueError("audio frame must contain little-endian float32 PCM samples")
    interleaved = np.frombuffer(frame, dtype="<f4")
    if not np.all(np.isfinite(interleaved)):
        raise ValueError("audio frame samples must be finite")
    if channel_count > 1:
        if len(interleaved) % channel_count:
            raise ValueError("audio frame sample count must align to channel_count")
        mono = interleaved.reshape(-1, channel_count).mean(axis=1).astype(np.float32)
    else:
        mono = np.asarray(interleaved, dtype=np.float32)
    return interleaved, mono


def decode_float32_pcm(frame: bytes | memoryview, *, channel_count: int) -> np.ndarray:
    """Decode interleaved little-endian float32 PCM and downmix to mono."""
    return decode_pcm_frame(frame, channel_count=channel_count)[1]


def status_reasons(
    existing: tuple[RealtimeReasonCode, ...],
    *,
    queue_depth: int,
    dropped_packets: int,
) -> tuple[RealtimeReasonCode, ...]:
    reasons = list(existing)
    if queue_depth > 0 and "queue_backpressure" not in reasons:
        reasons.append("queue_backpressure")
    if dropped_packets > 0 and "dropped_packets" not in reasons:
        reasons.append("dropped_packets")
    return tuple(reasons)
