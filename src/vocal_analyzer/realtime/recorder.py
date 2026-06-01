"""Temporary PCM recorder and WAV finalizer for realtime sessions."""

from __future__ import annotations

import os
import tempfile
import uuid
import wave
from pathlib import Path
from typing import Final

import numpy as np

from vocal_analyzer.engine.audio import (
    MIN_DURATION_SECONDS,
    AudioTooShortError,
    UnusableAudioError,
)

_FLOAT32_BYTES: Final[int] = np.dtype("<f4").itemsize
_INT16_MAX: Final[float] = float(np.iinfo(np.int16).max)


class PcmRecorder:
    """Buffer streamed float32 PCM to disk and finalize it as a WAV file."""

    def __init__(
        self,
        *,
        sample_rate_hz: int,
        channel_count: int = 1,
        temp_dir: Path | None = None,
        min_duration_s: float = MIN_DURATION_SECONDS,
    ) -> None:
        if isinstance(sample_rate_hz, bool) or sample_rate_hz < 8_000:
            raise ValueError("sample_rate_hz must be at least 8000")
        if isinstance(channel_count, bool) or channel_count < 1:
            raise ValueError("channel_count must be positive")
        if min_duration_s <= 0:
            raise ValueError("min_duration_s must be positive")
        self.sample_rate_hz = int(sample_rate_hz)
        self.channel_count = int(channel_count)
        self.min_duration_s = float(min_duration_s)
        self._temp_dir = Path(temp_dir) if temp_dir is not None else None
        if self._temp_dir is not None:
            self._temp_dir.mkdir(parents=True, exist_ok=True)
        raw_fd, raw_name = tempfile.mkstemp(
            prefix="vocal-analyzer-realtime-",
            suffix=".pcm",
            dir=self._temp_dir,
        )
        self._raw_handle = os.fdopen(raw_fd, "wb")
        self._raw_path = Path(raw_name)
        self._sample_frames = 0
        self._final_wav_path: Path | None = None
        self._discarded = False
        self._finalized = False
        self._finalize_failed = False

    @property
    def raw_path(self) -> Path:
        return self._raw_path

    @property
    def sample_frames(self) -> int:
        return self._sample_frames

    @property
    def duration_s(self) -> float:
        return self._sample_frames / self.sample_rate_hz

    @property
    def finalized_path(self) -> Path | None:
        return self._final_wav_path

    def append_samples(self, samples: np.ndarray) -> None:
        """Append mono or shaped float32 samples in the recorder's channel count."""
        self._ensure_open()
        frames = self._coerce_frames(samples)
        if frames.size == 0:
            return
        if not np.all(np.isfinite(frames)):
            raise UnusableAudioError(
                "Recording contains non-finite sample values and cannot be analyzed."
            )
        int16 = np.round(np.clip(frames, -1.0, 1.0) * _INT16_MAX).astype("<i2")
        self._raw_handle.write(int16.tobytes())
        self._sample_frames += len(frames)

    def append_float32_pcm(self, frame: bytes) -> None:
        """Append interleaved little-endian float32 PCM bytes."""
        self._ensure_open()
        if not frame:
            return
        if len(frame) % _FLOAT32_BYTES:
            raise ValueError("audio frame must contain little-endian float32 PCM samples")
        samples = np.frombuffer(frame, dtype="<f4")
        if len(samples) % self.channel_count:
            raise ValueError("audio frame sample count must align to channel_count")
        self.append_samples(samples.reshape(-1, self.channel_count))

    def finalize_wav(self, destination: Path | None = None) -> Path:
        """Write a WAV file and return its path."""
        self._ensure_open()
        self._validate_recording()
        destination = Path(destination) if destination is not None else self._default_wav_path()
        destination.parent.mkdir(parents=True, exist_ok=True)
        self._final_wav_path = destination
        try:
            self._raw_handle.flush()
            self._raw_handle.close()
            with wave.open(str(destination), "wb") as wav:
                wav.setnchannels(self.channel_count)
                wav.setsampwidth(2)
                wav.setframerate(self.sample_rate_hz)
                with self._raw_path.open("rb") as source:
                    while chunk := source.read(1024 * 1024):
                        wav.writeframesraw(chunk)
        except Exception:
            self._finalize_failed = True
            raise
        self._safe_unlink(self._raw_path)
        self._finalized = True
        return destination

    def discard(self) -> None:
        """Remove temporary and finalized audio artifacts."""
        if not self._raw_handle.closed:
            self._raw_handle.close()
        self._safe_unlink(self._raw_path)
        if self._final_wav_path is not None:
            self._safe_unlink(self._final_wav_path)
        self._discarded = True

    def _coerce_frames(self, samples: np.ndarray) -> np.ndarray:
        array = np.asarray(samples, dtype=np.float32)
        if array.ndim == 1:
            if self.channel_count != 1:
                if len(array) % self.channel_count:
                    raise ValueError("sample count must align to channel_count")
                return array.reshape(-1, self.channel_count)
            return array.reshape(-1, 1)
        if array.ndim == 2 and array.shape[1] == self.channel_count:
            return array
        raise ValueError("samples must be mono or shaped as (frames, channel_count)")

    def _validate_recording(self) -> None:
        if self._sample_frames == 0:
            raise UnusableAudioError("Recording is empty and cannot be analyzed.")
        duration = self.duration_s
        if duration < self.min_duration_s:
            raise AudioTooShortError(
                f"Recording is {duration:.1f}s — too short to analyze. "
                f"Minimum is {self.min_duration_s}s."
            )

    def _ensure_open(self) -> None:
        if self._discarded:
            raise ValueError("recorder has been discarded")
        if self._finalize_failed:
            raise ValueError("recorder finalization failed; discard it before retrying")
        if self._finalized:
            raise ValueError("recorder has already been finalized")

    def _default_wav_path(self) -> Path:
        base = self._temp_dir if self._temp_dir is not None else self._raw_path.parent
        return base / f"vocal-analyzer-realtime-{uuid.uuid4().hex}.wav"

    @staticmethod
    def _safe_unlink(path: Path) -> None:
        try:
            path.unlink()
        except FileNotFoundError:
            return
