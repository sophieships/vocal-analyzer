"""Make "another Python thread ran during this call" a test of interpreter release.

CPython hands the interpreter lock to a waiting thread in two ways: the holder blocks
(I/O, a lock, a native call that detaches), or the holder runs bytecode for longer than
the switch interval and is preempted. With the interval raised far above any test's
length, only the first remains, so a thread that made progress during a native call
proves that the call released the interpreter, whatever the host's speed or load. The
other threads must block regularly (an ``Event.wait`` with a timeout, a socket read) to
hand the interpreter back.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from contextlib import contextmanager

_NO_PREEMPTION_S = 600.0


@contextmanager
def without_preemption() -> Iterator[None]:
    """Threads switch only when the running one blocks, until the block exits."""
    previous = sys.getswitchinterval()
    sys.setswitchinterval(_NO_PREEMPTION_S)
    try:
        yield
    finally:
        sys.setswitchinterval(previous)
