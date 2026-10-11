"""Audio loading and validation."""

from __future__ import annotations

import logging
import math
import mmap
import os
import shutil
import subprocess
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import parselmouth

from vocal_analyzer.models.results import AudioInfo

logger = logging.getLogger(__name__)

SUPPORTED_EXTENSIONS = {".wav", ".mp3", ".aiff", ".aif", ".flac", ".m4a"}
# Praat reads the other supported formats itself; these are transcoded to WAV with ffmpeg.
FFMPEG_EXTENSIONS = {".m4a"}
FFMPEG_MISSING_MESSAGE = (
    "Reading .m4a files needs ffmpeg. Install ffmpeg, or convert the file to WAV."
)
MIN_DURATION_SECONDS = 1.0
PREPROCESS_TARGET_HZ = 16_000
# Conservative memory budget: files whose estimated in-memory size exceeds
# this are rejected before loading. After loading, mono conversion + 16 kHz
# downsampling typically reduce the working set substantially, so most
# practical recordings that pass this check fit comfortably during analysis.
MEMORY_BUDGET_BYTES = 2 * 1024**3  # 2 GB
# A crafted file can keep ffmpeg decoding for a long time; a 500 MB upload
# transcodes in well under this.
FFMPEG_TIMEOUT_SECONDS = 300


class AudioLoadError(Exception):
    """Failed to load an audio file."""


class AudioTooShortError(Exception):
    """Audio file is shorter than MIN_DURATION_SECONDS."""


class UnusableAudioError(Exception):
    """Audio cannot be analyzed reliably."""


def load_audio(path: Path) -> parselmouth.Sound:
    """Load an audio file via parselmouth (Praat).

    Supports WAV, MP3, AIFF and FLAC, and M4A when ffmpeg is installed.
    """
    path = Path(path)

    if not path.exists():
        raise AudioLoadError(f"File not found: {path}")

    if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise AudioLoadError(
            f"Unsupported format '{path.suffix}'. "
            f"Supported: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
        )

    _check_file_size(path)

    try:
        if path.suffix.lower() == ".flac":
            _check_flac_decoded_size(path)
        if path.suffix.lower() == ".mp3":
            _check_mp3_decoded_size(path)
        if path.suffix.lower() in FFMPEG_EXTENSIONS:
            sound = _load_with_ffmpeg(path)
        else:
            sound = parselmouth.Sound(str(path))
        if sound.n_channels > 1:
            sound = sound.convert_to_mono()
        return sound
    except (OSError, parselmouth.PraatError) as e:
        raise AudioLoadError(f"Failed to load '{path.name}': {e}") from e


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


def _load_with_ffmpeg(path: Path) -> parselmouth.Sound:
    if not ffmpeg_available():
        raise AudioLoadError(FFMPEG_MISSING_MESSAGE)
    # The 16-bit output expands 4x when Praat loads it as float64, so the
    # output is capped at a quarter of the memory budget; ffmpeg stops
    # writing at the cap, and output that reached it is refused.
    wav_limit = MEMORY_BUDGET_BYTES // 4
    with tempfile.TemporaryDirectory() as directory:
        wav = Path(directory) / "decoded.wav"
        command = [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(path),
            "-c:a",
            "pcm_s16le",
            "-fs",
            str(wav_limit),
            str(wav),
        ]
        try:
            subprocess.run(
                command,
                check=True,
                capture_output=True,
                text=True,
                timeout=FFMPEG_TIMEOUT_SECONDS,
            )
        except subprocess.CalledProcessError as e:
            raise AudioLoadError(f"Failed to load '{path.name}': {e.stderr.strip()}") from e
        except subprocess.TimeoutExpired as e:
            raise AudioLoadError(
                f"Failed to load '{path.name}': decoding took longer than "
                f"{FFMPEG_TIMEOUT_SECONDS} seconds."
            ) from e
        if wav.stat().st_size >= wav_limit:
            raise _over_budget(path.stat().st_size)
        return parselmouth.Sound(str(wav))


def _check_flac_decoded_size(path: Path) -> None:
    """Reject a FLAC file whose decoded samples exceed the memory budget.

    FLAC compresses silence and steady tones far below the 4x file-size
    estimate, so the sample count in its STREAMINFO block is checked too. A
    file without that count (FLAC allows 0 for "unknown") is refused, because
    its decoded size cannot be bounded before Praat decodes it.
    """
    with path.open("rb") as handle:
        head = handle.read(42)
    # "fLaC", a 4-byte metadata block header, then STREAMINFO: sample rate
    # (20 bits), channels - 1 (3), bits per sample - 1 (5), total samples (36).
    packed = int.from_bytes(head[18:26], "big")
    channels = ((packed >> 41) & 0x7) + 1
    total_samples = packed & 0xFFFFFFFFF
    if len(head) < 42 or head[:4] != b"fLaC" or head[4] & 0x7F != 0 or total_samples == 0:
        raise AudioLoadError(
            f"Failed to load '{path.name}': the FLAC header does not give the recording's length."
        )
    if total_samples * channels * 8 > MEMORY_BUDGET_BYTES:
        raise _over_budget(path.stat().st_size)


# MPEG audio frame header tables, as in web/app/application/audio-length.ts:
# kbit/s by [MPEG-1?][layer][bitrate index], and Hz by [version bits][rate index].
_MP3_BITRATES_KBPS = {
    True: {
        1: (0, 32, 64, 96, 128, 160, 192, 224, 256, 288, 320, 352, 384, 416, 448),
        2: (0, 32, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 384),
        3: (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320),
    },
    False: {
        1: (0, 32, 48, 56, 64, 80, 96, 112, 128, 144, 160, 176, 192, 224, 256),
        2: (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),
        3: (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),
    },
}
_MP3_SAMPLE_RATES = {3: (44100, 48000, 32000), 2: (22050, 24000, 16000), 0: (11025, 12000, 8000)}


def _mp3_frame(header: bytes) -> tuple[int, int] | None:
    """Return (frame length in bytes, decoded samples across channels) for one header.

    Free-format bitrates, which carry no frame length, are not read.
    """
    if len(header) < 4 or header[0] != 0xFF or header[1] & 0xE0 != 0xE0:
        return None
    version = (header[1] >> 3) & 3
    layer = 4 - ((header[1] >> 1) & 3)
    bitrate_index = header[2] >> 4
    rate_index = (header[2] >> 2) & 3
    padding = (header[2] >> 1) & 1
    if version == 1 or layer == 4 or bitrate_index in (0, 15) or rate_index == 3:
        return None
    mpeg1 = version == 3
    bitrate = _MP3_BITRATES_KBPS[mpeg1][layer][bitrate_index] * 1000
    sample_rate = _MP3_SAMPLE_RATES[version][rate_index]
    channels = 1 if header[3] >> 6 == 3 else 2
    if layer == 1:
        return (12 * bitrate // sample_rate + padding) * 4, 384 * channels
    samples = 576 if layer == 3 and not mpeg1 else 1152
    return samples // 8 * bitrate // sample_rate + padding, samples * channels


def _check_mp3_decoded_size(path: Path) -> None:
    """Reject an MP3 file whose decoded samples exceed the memory budget.

    Frame headers are walked from the first header that another header follows,
    so a stray sync word in tag data is not taken for audio. After bytes that are
    not a frame (a tag between joined files, or damage), the walk resyncs the same
    way, because Praat's decoder also resyncs and decodes the frames that follow.
    The walk stops once the budget is exceeded, so its cost stays bounded. A file
    with no frames is refused, because its decoded size cannot be bounded.
    """
    file_bytes = path.stat().st_size
    found = False
    if file_bytes >= 4:
        with (
            path.open("rb") as handle,
            mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ) as data,
        ):
            offset = 0
            if data[:3] == b"ID3" and file_bytes >= 10:
                size = (data[6] & 0x7F) << 21 | (data[7] & 0x7F) << 14
                size |= (data[8] & 0x7F) << 7 | data[9] & 0x7F
                offset = 10 + size + (10 if data[5] & 0x10 else 0)
            decoded_bytes = 0
            synced = False
            while offset >= 0 and offset + 4 <= file_bytes:
                frame = _mp3_frame(data[offset : offset + 4])
                end = offset + frame[0] if frame is not None else 0
                if (
                    frame is not None
                    and end <= file_bytes
                    and (synced or _mp3_frame(data[end : end + 4]) is not None)
                ):
                    found = synced = True
                    decoded_bytes += frame[1] * 8
                    if decoded_bytes > MEMORY_BUDGET_BYTES:
                        raise _over_budget(file_bytes)
                    offset = end
                else:
                    synced = False
                    offset = data.find(b"\xff", offset + 1)
    if not found:
        raise AudioLoadError(f"Failed to load '{path.name}': no MP3 audio frames were found.")


def _check_file_size(path: Path) -> None:
    """Reject files whose estimated in-memory size exceeds the budget.

    WAV files expand roughly 4x from 16-bit PCM (2 bytes/sample) to float64
    (8 bytes/sample). Compressed formats expand further, so FLAC and MP3 are
    also checked by their decoded length and M4A by ffmpeg's output cap.
    """
    try:
        file_bytes = path.stat().st_size
    except OSError as exc:
        logger.warning(
            "Could not stat '%s' for size check (%s); skipping memory budget guard.",
            path,
            exc,
        )
        return
    if file_bytes * 4 > MEMORY_BUDGET_BYTES:
        raise _over_budget(file_bytes)


def _over_budget(file_bytes: int) -> AudioLoadError:
    return AudioLoadError(
        f"File is too large ({file_bytes / (1024**2):.0f} MB). Estimated in-memory size "
        f"exceeds the {MEMORY_BUDGET_BYTES // (1024**3)} GB budget. "
        "Consider trimming or splitting the recording before analysis."
    )


def preprocess_audio(sound: parselmouth.Sound) -> parselmouth.Sound:
    """Downsample to 16 kHz when the source sample rate is higher.

    16 kHz is this tool's preprocessing target: high enough for formant and
    voice-quality analysis (8 kHz Nyquist covers all measured frequencies),
    and low enough to reduce memory and computation. Praat's Burg formant
    tracker internally resamples to 2x the formant ceiling (~9-13 kHz
    depending on configuration) anyway.

    Audio already at or below 16 kHz passes through unchanged — no upsampling.
    """
    if sound.sampling_frequency > PREPROCESS_TARGET_HZ:
        return sound.resample(PREPROCESS_TARGET_HZ, 50)
    return sound


def too_short_message(duration_s: float, minimum_s: float) -> str:
    # Floored, so a 0.96 s recording reads 0.9s and never shows the minimum it missed.
    shown = math.floor(duration_s * 10) / 10
    return f"Recording is {shown:.1f}s — too short to analyze. Minimum is {minimum_s}s."


def validate_audio(sound: parselmouth.Sound, file_path: Path) -> AudioInfo:
    """Validate audio and return metadata.

    Raises if the recording is structurally invalid or too short to analyze.
    """
    duration = sound.get_total_duration()
    sample_rate = int(sound.sampling_frequency)
    num_channels = sound.n_channels
    values = np.asarray(sound.values)

    if values.size == 0:
        raise UnusableAudioError("Recording is empty and cannot be analyzed.")
    if not np.isfinite(values).all():
        raise UnusableAudioError(
            "Recording contains non-finite sample values and cannot be analyzed."
        )

    if duration < MIN_DURATION_SECONDS:
        raise AudioTooShortError(too_short_message(duration, MIN_DURATION_SECONDS))

    try:
        mtime = os.path.getmtime(file_path)
        recording_date: str | None = datetime.fromtimestamp(mtime, tz=UTC).isoformat()
    except OSError:
        recording_date = None

    return AudioInfo(
        duration_seconds=round(duration, 2),
        sample_rate=sample_rate,
        num_channels=num_channels,
        file_path=str(file_path),
        recording_date=recording_date,
    )
