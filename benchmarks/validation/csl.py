"""Kay CSL ``FORMDS16`` files: the 16-bit mono format of the Saarbrücken Voice Database."""

from __future__ import annotations

import struct
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import parselmouth


def _csl_chunks(payload: bytes) -> Iterator[tuple[bytes, int, int]]:
    """Yield each chunk's id, body offset and declared size from a CSL ``FORMDS16`` file."""
    if payload[:8] != b"FORMDS16":
        raise ValueError("Not a CSL FORMDS16 file")
    position = 12
    while position + 8 <= len(payload):
        chunk_id = payload[position : position + 4]
        (size,) = struct.unpack("<I", payload[position + 4 : position + 8])
        if chunk_id in {b"SD_B", b"SDAB"}:
            raise ValueError(f"CSL chunk {chunk_id!r} (second channel) is not supported")
        yield chunk_id, position + 8, size
        position += 8 + size + (size & 1)


def _csl_sample_rate(payload: bytes, offset: int) -> int:
    (sample_rate,) = struct.unpack("<i", payload[offset + 20 : offset + 24])
    return int(sample_rate)


def read_csl(payload: bytes) -> tuple[np.ndarray, int]:
    """Decode a mono Kay CSL ``FORMDS16`` file into int16 samples and the sample rate."""
    sample_rate: int | None = None
    samples: np.ndarray | None = None
    for chunk_id, offset, size in _csl_chunks(payload):
        if chunk_id in {b"HEDR", b"HDR8"}:
            sample_rate = _csl_sample_rate(payload, offset)
        elif chunk_id == b"SDA_":
            samples = np.frombuffer(payload[offset : offset + size], dtype="<i2")
    if sample_rate is None or samples is None:
        raise ValueError("CSL file lacks a HEDR/HDR8 header or SDA_ data chunk")
    return samples, sample_rate


def duration_s(head: bytes, member_size: int) -> float:
    """Return a CSL file's length from its first bytes and its size in the archive.

    ``head`` must reach the SDA_ chunk header; the samples run from there to the end of
    the member, which holds for every SVD speech file.
    """
    sample_rate: int | None = None
    for chunk_id, offset, _size in _csl_chunks(head):
        if chunk_id in {b"HEDR", b"HDR8"}:
            sample_rate = _csl_sample_rate(head, offset)
        elif chunk_id == b"SDA_":
            if sample_rate is None:
                break
            return (member_size - offset) // 2 / sample_rate
    raise ValueError("CSL head lacks a HEDR/HDR8 header before the SDA_ chunk")


def read_sound(path: Path) -> parselmouth.Sound:
    """Load a CSL file as a Praat sound at its native rate."""
    samples, sample_rate = read_csl(path.read_bytes())
    return parselmouth.Sound(samples.astype(float) / 32768.0, sampling_frequency=sample_rate)
