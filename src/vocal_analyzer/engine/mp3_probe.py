"""Print the sample count and info text of an MP3 opened as a Praat LongSound.

Outside the browser, `audio.load_audio` runs this in a child process before decoding
an MP3, because Praat's MP3 reader kills the process on some malformed files: it
divides by zero when it finds fewer than two frame headers (SIGFPE on x86) and
segfaults on others.
"""

from __future__ import annotations

import sys
import warnings

import parselmouth

NO_FRAMES_EXIT = 3


def scan(path: str) -> tuple[int, str] | None:
    """Return the LongSound's sample count and info text, or None if Praat finds no frames."""
    try:
        with warnings.catch_warnings():
            # Praat warns on every MP3 LongSound that its times can be off by tens of
            # milliseconds; only the sample count is read here.
            warnings.simplefilter("ignore", parselmouth.PraatWarning)
            long_sound = parselmouth.praat.call("Open long sound file", path)
    except parselmouth.PraatError:
        return None
    return parselmouth.praat.call(long_sound, "Get number of samples"), str(long_sound)


def main(path: str) -> int:
    scanned = scan(path)
    if scanned is None:
        return NO_FRAMES_EXIT
    samples, info = scanned
    print(samples)
    print(info)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
