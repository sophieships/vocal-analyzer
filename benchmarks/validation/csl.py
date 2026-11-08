"""Kay CSL ``FORMDS16`` files: the 16-bit mono format of the Saarbrücken Voice Database."""

from __future__ import annotations

import struct
from pathlib import Path

import numpy as np
import parselmouth


def read_csl(payload: bytes) -> tuple[np.ndarray, int]:
    """Decode a mono Kay CSL ``FORMDS16`` file into int16 samples and the sample rate."""
    if payload[:8] != b"FORMDS16":
        raise ValueError("Not a CSL FORMDS16 file")
    position = 12
    sample_rate: int | None = None
    samples: np.ndarray | None = None
    while position + 8 <= len(payload):
        chunk_id = payload[position : position + 4]
        (size,) = struct.unpack("<I", payload[position + 4 : position + 8])
        body = payload[position + 8 : position + 8 + size]
        if chunk_id in {b"HEDR", b"HDR8"}:
            (sample_rate,) = struct.unpack("<i", body[20:24])
        elif chunk_id == b"SDA_":
            samples = np.frombuffer(body, dtype="<i2")
        elif chunk_id in {b"SD_B", b"SDAB"}:
            raise ValueError(f"CSL chunk {chunk_id!r} (second channel) is not supported")
        position += 8 + size + (size & 1)
    if sample_rate is None or samples is None:
        raise ValueError("CSL file lacks a HEDR/HDR8 header or SDA_ data chunk")
    return samples, sample_rate


def read_sound(path: Path) -> parselmouth.Sound:
    """Load a CSL file as a Praat sound at its native rate."""
    samples, sample_rate = read_csl(path.read_bytes())
    return parselmouth.Sound(samples.astype(float) / 32768.0, sampling_frequency=sample_rate)
