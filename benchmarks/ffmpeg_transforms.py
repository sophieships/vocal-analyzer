"""ffmpeg lookup and the pitch shift that builds the F0 boundary controls."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path


def require_ffmpeg() -> str:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        raise FileNotFoundError("ffmpeg is required to build MP3 and pitch-shift controls.")
    return ffmpeg


def pitch_shift(input_path: Path, output_path: Path, ratio: float) -> None:
    ffmpeg = require_ffmpeg()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [
            ffmpeg,
            "-y",
            "-loglevel",
            "error",
            "-i",
            str(input_path),
            "-af",
            f"asetrate=44100*{ratio},aresample=44100,atempo={1 / ratio}",
            str(output_path),
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"ffmpeg pitch shift failed (exit {result.returncode}): {result.stderr.strip()}"
        )
