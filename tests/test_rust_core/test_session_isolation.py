"""Two live sessions on one thread give the bytes each gives alone.

Each session caches FFT twiddles, Bluestein chirps and kernel spectra, and windows, and
installs its caches on its thread for each call. Each session here runs alone on a new
thread, and then interleaved with another session chunk by chunk on one thread. Pairs at
different rates and chunkings use different transform lengths; a pair at one rate uses
the same ones.
"""

from __future__ import annotations

import json
import threading
from itertools import zip_longest

import numpy as np
import pytest
import vocal_analyzer_core

from tests.test_rust_core.analyzer_config import run_config
from tests.test_rust_core.replay import ReplayStream, replay_streams

STREAMS = {stream.name: stream for stream in replay_streams()}
PAIRS = [
    ("vowel-180-48000-20ms", "jfk-44100-awkward"),
    ("cmu-slt-a0001-44100-20ms", "fricative-48000-awkward"),
    ("vowel-260-48000-20ms", "alternating-48000-20ms"),
]


def _session(stream: ReplayStream) -> vocal_analyzer_core.StreamingAnalyzer:
    config = json.dumps(run_config(stream.sample_rate_hz).to_dict())
    return vocal_analyzer_core.StreamingAnalyzer(config, clock=lambda: 0.0)


def _calls(stream: ReplayStream) -> list[tuple[np.ndarray, float]]:
    """Each chunk with its timestamp, in seconds from the stream's first sample."""
    starts = np.cumsum((0, *stream.chunk_sizes[:-1]))
    return [
        (chunk, int(start) / stream.sample_rate_hz)
        for chunk, start in zip(stream.chunks(), starts, strict=True)
    ]


def _feed(
    session: vocal_analyzer_core.StreamingAnalyzer,
    stream: ReplayStream,
    call: tuple[np.ndarray, float],
) -> str:
    chunk, timestamp_s = call
    return session.accept_samples(
        chunk, sample_rate_hz=stream.sample_rate_hz, timestamp_s=timestamp_s
    )


def _alone_on_a_new_thread(stream: ReplayStream) -> list[str]:
    outputs: list[str] = []

    def run() -> None:
        session = _session(stream)
        outputs.extend(_feed(session, stream, call) for call in _calls(stream))

    thread = threading.Thread(target=run)
    thread.start()
    thread.join()
    return outputs


@pytest.mark.parametrize("pair", PAIRS, ids="+".join)
def test_interleaved_sessions_match_each_session_alone(pair: tuple[str, str]) -> None:
    streams = [STREAMS[name] for name in pair]
    alone = [_alone_on_a_new_thread(stream) for stream in streams]
    sessions = [_session(stream) for stream in streams]
    interleaved: list[list[str]] = [[], []]
    for calls in zip_longest(*(_calls(stream) for stream in streams)):
        for which, call in enumerate(calls):
            if call is not None:
                interleaved[which].append(_feed(sessions[which], streams[which], call))
    assert sum(text != "[]" for text in alone[0]) > 0
    assert sum(text != "[]" for text in alone[1]) > 0
    assert interleaved == alone
