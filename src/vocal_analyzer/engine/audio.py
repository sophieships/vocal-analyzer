"""Audio loading and validation."""

from __future__ import annotations

import logging
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import parselmouth

from vocal_analyzer.engine import mp3_probe
from vocal_analyzer.engine.saved import core
from vocal_analyzer.models.results import AudioInfo

logger = logging.getLogger(__name__)

SUPPORTED_EXTENSIONS = {".wav", ".mp3", ".aiff", ".aif", ".flac", ".m4a"}
# Voice memos are transcoded to WAV with ffmpeg.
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
# The MP3 frame scan finished in under 1 s, child start-up included, on a 518 MB file
# (the largest the file-size check admits is 512 MiB); a crafted file that keeps it
# running longer is refused. Most of the child's time is starting Python and importing
# parselmouth, which a heavily loaded host can stretch past 30 s, so the limit matches
# the ffmpeg transcode's.
MP3_PROBE_TIMEOUT_SECONDS = FFMPEG_TIMEOUT_SECONDS


class AudioLoadError(Exception):
    """Failed to load an audio file."""


class AudioTooShortError(Exception):
    """Audio file is shorter than MIN_DURATION_SECONDS."""


class UnusableAudioError(Exception):
    """Audio cannot be analyzed reliably."""


def load_audio(path: Path) -> parselmouth.Sound:
    """Load mono audio for Praat analysis.

    Supports WAV, MP3, AIFF and FLAC, and M4A when ffmpeg is installed.
    """
    path = Path(path)

    if not path.exists():
        raise AudioLoadError(f"File not found: {path.name}")

    if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise AudioLoadError(
            f"Unsupported format '{path.suffix}'. "
            f"Supported: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
        )

    _check_file_size(path)

    try:
        with path.open("rb") as handle:
            head = handle.read(4)
        if (
            head.startswith(b"ID3")
            or int.from_bytes(head[:2], "big") & 0xFFE0 == 0xFFE0
            or (path.suffix.lower() == ".mp3" and head not in {b"RIFF", b"FORM", b"fLaC"})
        ):
            return _load_mp3(path)
        if head.startswith(b"fLaC") or path.suffix.lower() == ".flac":
            _check_flac_decoded_size(path)
        if path.suffix.lower() in FFMPEG_EXTENSIONS:
            sound = _load_with_ffmpeg(path)
        else:
            sound = parselmouth.Sound(str(path))
        if sound.n_channels > 1:
            sound = sound.convert_to_mono()
        return sound
    except (OSError, parselmouth.PraatError) as e:
        raise _load_failed(path, str(e)) from e


def _load_failed(path: Path, reason: str, decoded: Path | None = None) -> AudioLoadError:
    """Build the error for ``path`` from the text Praat or ffmpeg gave.

    Both name files by their full path, and the message is shown on the
    Recordings page and in the jobs API, so each folder is left out.
    ``decoded`` is the temporary file ffmpeg writes.
    """
    for file in (path.absolute(), path, decoded):
        if file is not None:
            reason = reason.replace(str(file), path.name)
    for folder in (path.absolute().parent, decoded.parent if decoded else None):
        if folder is not None:
            # The separator keeps a longer name that starts with the folder's whole.
            reason = reason.replace(os.path.join(folder, ""), "")
    return AudioLoadError(f"Failed to load '{path.name}': {reason}")


def _load_mp3(path: Path) -> parselmouth.Sound:
    from vocal_analyzer_core import decode_mp3

    _check_mp3_decoded_size(path)
    try:
        samples, rate = decode_mp3(path.read_bytes(), MEMORY_BUDGET_BYTES // 8)
    except ValueError as exc:
        raise AudioLoadError(f"Failed to load '{path.name}': {exc}") from exc
    return parselmouth.Sound(samples, sampling_frequency=rate)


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
            raise _load_failed(path, e.stderr.strip(), wav) from e
        except subprocess.TimeoutExpired as e:
            raise AudioLoadError(
                f"Failed to load '{path.name}': decoding took longer than "
                f"{FFMPEG_TIMEOUT_SECONDS} seconds."
            ) from e
        if wav.stat().st_size >= wav_limit:
            raise _over_budget(path.stat().st_size)
        try:
            return parselmouth.Sound(str(wav))
        except parselmouth.PraatError as e:
            raise _load_failed(path, str(e), wav) from e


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


def _scan_mp3(path: Path) -> tuple[int, str] | None:
    """Return the sample count and info text of `path` opened as a Praat LongSound.

    Returns None when Praat finds no audio frames or its scan crashes. A scan that
    fails otherwise or runs past `MP3_PROBE_TIMEOUT_SECONDS` is refused.
    """
    if sys.platform == "emscripten":
        # The browser runtime cannot start a process, so the scan runs in this one.
        return mp3_probe.scan(str(path))
    try:
        probe = subprocess.run(
            [sys.executable, "-m", "vocal_analyzer.engine.mp3_probe", str(path)],
            check=True,
            capture_output=True,
            text=True,
            timeout=MP3_PROBE_TIMEOUT_SECONDS,
        )
    except subprocess.CalledProcessError as e:
        if e.returncode == mp3_probe.NO_FRAMES_EXIT or e.returncode < 0:
            return None
        raise AudioLoadError(
            f"Failed to load '{path.name}': the MP3 scan exited with status {e.returncode}."
        ) from e
    except subprocess.TimeoutExpired as e:
        # subprocess.run kills the child before raising.
        raise AudioLoadError(
            f"Failed to load '{path.name}': scanning the MP3 took longer than "
            f"{MP3_PROBE_TIMEOUT_SECONDS} seconds."
        ) from e
    samples, info = probe.stdout.split("\n", 1)
    return int(samples), info


def _check_mp3_decoded_size(path: Path) -> None:
    """Reject an MP3 file whose decoded samples exceed the memory budget.

    Keep the original per-channel Praat budget, including free-format frames.
    LongSound scans without decoding. Run it in a child process where available
    because some malformed streams crash the scanner. The shared decoder also
    bounds the actual mono output independently of this estimate.
    """
    scanned = _scan_mp3(path)
    if scanned is None:
        raise AudioLoadError(
            f"Failed to load '{path.name}': Praat could not read any MP3 audio frames."
        )
    samples, info = scanned
    # Praat has no query for a LongSound's channel count; its info text gives it.
    channels = re.search(r"^Number of channels: (\d+)$", info, re.MULTILINE)
    if channels is None:
        raise AudioLoadError(
            f"Failed to load '{path.name}': Praat did not report the number of channels."
        )
    if samples * int(channels[1]) * 8 > MEMORY_BUDGET_BYTES:
        raise _over_budget(path.stat().st_size)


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
    rate = round(sound.sampling_frequency)
    if rate > PREPROCESS_TARGET_HZ:
        # Subsecond clips also use this resampler outside recording validation.
        channels = [core.preprocess_saved_audio(x, rate, True, 0.0) for x in sound.values]
        samples = channels[0] if len(channels) == 1 else np.stack(channels)
        return parselmouth.Sound(samples, PREPROCESS_TARGET_HZ, sound.xmin)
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
    try:
        for channel in sound.values:
            core.preprocess_saved_audio(
                channel, round(sound.sampling_frequency), False, MIN_DURATION_SECONDS
            )
    except ValueError as error:
        if str(error) == "Recording is too short":
            raise AudioTooShortError(too_short_message(duration, MIN_DURATION_SECONDS)) from error
        raise UnusableAudioError(str(error)) from error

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
