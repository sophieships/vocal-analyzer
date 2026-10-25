"""Encode spikes/fixtures/cmu-slt-a0001.wav to FLAC for the provenance tests (ADR 0004).

The pytest fixture ``cmu_slt_flac`` and the browser e2e setup both call this, so the
FLAC is never committed. Run it as ``uv run python scripts/encode_flac_fixture.py OUT``.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

SOURCE_WAV = Path(__file__).resolve().parents[1] / "spikes" / "fixtures" / "cmu-slt-a0001.wav"


def encode_flac_fixture(output: Path) -> Path:
    """Write the FLAC encoding of ``SOURCE_WAV`` to ``output`` and return ``output``."""
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        raise RuntimeError("ffmpeg is not on PATH; the FLAC fixture cannot be encoded.")
    output.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            ffmpeg, "-nostdin", "-v", "error", "-y", "-i", str(SOURCE_WAV),
            "-c:a", "flac", "-fflags", "+bitexact", "-map_metadata", "-1", str(output),
        ],
        check=True,
    )
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Path of the FLAC file to write.")
    args = parser.parse_args()
    try:
        print(encode_flac_fixture(args.output))
    except (RuntimeError, subprocess.CalledProcessError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
