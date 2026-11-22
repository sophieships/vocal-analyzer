"""Make "another Python thread ran during this call" a test of interpreter release.

CPython hands the interpreter lock to a waiting thread in two ways: the holder blocks
(I/O, a lock, a native call that detaches), or the holder runs bytecode for longer than
the switch interval and is preempted. With the interval raised far above any test's
length, only the first remains, so a thread that made progress during a native call
proves that the call released the interpreter.

Release lets the other thread run but does not schedule it: on a loaded host it can get
no CPU time during one call. ``observer_runs_during`` therefore repeats the call until
the observer has made progress during one, within a time budget. A call that releases
the interpreter passes once the observer is scheduled during any repeat; a call that
holds it never shows progress and fails when the budget runs out.
"""

from __future__ import annotations

import sys
import threading
import time
from collections.abc import Callable, Iterator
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


def observer_runs_during(attempt: Callable[[list[None]], bool], *, budget_s: float = 30.0) -> bool:
    """Whether an observer thread made progress during one of the repeated ``attempt`` calls.

    The observer appends to a list, then blocks for 1 ms, until stopped. ``attempt`` receives
    that list and returns whether it grew during the call under test. Attempts repeat with
    preemption off until one returns True or ``budget_s`` has passed.
    """
    passes: list[None] = []
    running = threading.Event()
    stop = threading.Event()

    def loop() -> None:
        running.set()
        while not stop.is_set():
            passes.append(None)
            stop.wait(0.001)

    deadline = time.monotonic() + budget_s
    with without_preemption():
        thread = threading.Thread(target=loop)
        thread.start()
        running.wait()
        try:
            while True:
                if attempt(passes):
                    return True
                if time.monotonic() >= deadline:
                    return False
        finally:
            stop.set()
            thread.join()
