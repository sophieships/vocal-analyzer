"""Print the sample count and info text of an MP3 opened as a Praat LongSound.

`audio.load_audio` runs this in a child process before decoding an MP3, because
Praat's MP3 reader kills the process on some malformed files: it divides by zero
when it finds fewer than two frame headers (SIGFPE on x86) and segfaults on others.
"""

from __future__ import annotations

import sys
import warnings

import parselmouth

NO_FRAMES_EXIT = 3


def main(path: str) -> int:
    try:
        with warnings.catch_warnings():
            # Praat warns on every MP3 LongSound that its times can be off by tens of
            # milliseconds; only the sample count is read here.
            warnings.simplefilter("ignore", parselmouth.PraatWarning)
            long_sound = parselmouth.praat.call("Open long sound file", path)
    except parselmouth.PraatError:
        return NO_FRAMES_EXIT
    print(parselmouth.praat.call(long_sound, "Get number of samples"))
    print(long_sound)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
