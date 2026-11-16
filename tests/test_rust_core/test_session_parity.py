"""The binding's analyzer rejects what ``StreamingAnalyzer`` and ``BrowserRealtimeSession`` reject.

Each case gives the binding an input on a fresh session and compares the outcome with
the reference's, committed by ``generate_packet_fixtures.py`` under the input's key
(``pcm_key``, ``samples_key``): the packets (with both clocks fixed) or the error
message. The reference unpacks ``accept_pcm_json``'s metadata as keyword arguments, so a non-object,
an unknown, repeated or missing key, a non-numeric timestamp and a non-numeric count
raise ``TypeError`` there; the binding raises ``ValueError`` with the same message. The
checks run in the reference's order in both: the metadata's keys as Python binds them,
then the frame, then the timestamp, and the queue values only when the frame produces a
packet, after the analysis. A frame may be any C-contiguous byte buffer, and the sample
rate any value equal to the configured one. One difference is asserted as such: an
integer count beyond 64 bits, which the reference accepts.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from typing import Any

import numpy as np
import pytest
import vocal_analyzer_core

from tests.test_rust_core.packet_fixture import packet_fixtures

CONFIG = {"schema_version": "realtime-config-v1", "channel_count": 2}
HOP = np.zeros(640, dtype="<f4").tobytes()
SAMPLES_CONFIG = {"schema_version": "realtime-config-v1"}
NO_PACKET_META = '{"timestamp_s": 0.0001, "queue_depth": -1}'
BEYOND_64_BITS_META = json.dumps({"timestamp_s": 0, "queue_depth": 10**23})


def pcm_key(pcm: Any, meta: str) -> str:
    """A ``PCM_CASES`` input, by its buffer's type and bytes and the metadata."""
    digest = hashlib.sha256(bytes(pcm)).hexdigest()
    return f"pcm {type(pcm).__name__} {digest} {meta}"


def samples_key(samples: Any, sample_rate_hz: Any, timestamp_s: Any) -> str:
    """A ``SAMPLE_CASES`` input, by its samples' type, dtype, shape and bytes, and the
    rate's and timestamp's reprs."""
    array = np.asarray(samples)
    digest = hashlib.sha256(array.tobytes()).hexdigest()
    shape = "x".join(map(str, array.shape))
    kind = f"{type(samples).__name__} {array.dtype} {shape} {digest}"
    return f"samples {kind} {sample_rate_hz!r} {type(sample_rate_hz).__name__} {timestamp_s!r}"


def _outcome(call: Callable[[], str]) -> list[str]:
    try:
        return ["ok", call()]
    except (TypeError, ValueError) as error:
        return ["error", str(error)]


def _reference(key: str) -> list[str]:
    outcome: list[str] = packet_fixtures()["sessions"][key]
    return outcome


# Each a frame and its metadata on a fresh session with CONFIG.
PCM_CASES = [
    (HOP, "[]"),
    (HOP, "1"),
    (HOP, "null"),
    (HOP, '{"x": 1, "timestamp_s": 0}'),
    (HOP, '{"timestamp_s": 0, "x": 1}'),
    (HOP, "{}"),
    (HOP, '{"pcm": 1, "timestamp_s": 0}'),
    (HOP, '{"self": 1, "timestamp_s": 0}'),
    (HOP, '{"timestamp_s": "a"}'),
    (HOP, '{"timestamp_s": null}'),
    (HOP, '{"timestamp_s": [0]}'),
    (HOP, '{"timestamp_s": true}'),
    (HOP, '{"timestamp_s": 2}'),
    (HOP, '{"timestamp_s": -1}'),
    (HOP, '{"timestamp_s": 1e400}'),
    (HOP, '{"timestamp_s": 0, "queue_depth": 1.5}'),
    (HOP, '{"timestamp_s": 0, "queue_depth": "a"}'),
    (HOP, '{"timestamp_s": 0, "dropped_packets": null}'),
    (HOP, '{"timestamp_s": 0, "dropped_packets": {}}'),
    (HOP, '{"timestamp_s": 0, "queue_depth": true}'),
    (HOP, '{"timestamp_s": 0, "queue_depth": -1}'),
    (HOP, '{"timestamp_s": 0, "dropped_samples": -1, "queue_depth": -1}'),
    (HOP, '{"timestamp_s": 0, "dropped_samples": -1, "dropped_packets": 2.0}'),
    (HOP, '{"timestamp_s": 0, "dropped_samples": "x", "queue_depth": -1}'),
    (HOP, '{"timestamp_s": 0, "queue_depth": 2, "dropped_packets": 3, "dropped_samples": 9}'),
    (HOP, "{"),
    (b"", '{"timestamp_s": 0}'),
    (b"\x00\x00\x00", '{"timestamp_s": 0}'),
    (np.zeros(3, dtype="<f4").tobytes(), '{"timestamp_s": 0}'),
    (np.array([np.nan, 0.0], dtype="<f4").tobytes(), '{"timestamp_s": 0}'),
    (b"", '{"timestamp_s": null}'),
    (b"123", '{"timestamp_s": "a"}'),
    (b"\x00\x00\x00", '{"timestamp_s": [0]}'),
    (np.array([np.nan, 0.0], dtype="<f4").tobytes(), '{"timestamp_s": null}'),
    (np.zeros(3, dtype="<f4").tobytes(), '{"timestamp_s": -1}'),
    (b"", '{"timestamp_s": 0, "queue_depth": "a"}'),
    (b"", '{"x": 1}'),
    (b"", "{}"),
    (b"", "[]"),
    (HOP, '{"timestamp_s": NaN}'),
    (bytearray(HOP), '{"timestamp_s": 0}'),
    (memoryview(HOP), '{"timestamp_s": 0, "queue_depth": 1}'),
    (memoryview(b""), '{"timestamp_s": null}'),
]


@pytest.mark.parametrize(("pcm", "meta"), PCM_CASES)
def test_accept_pcm_json_matches_the_browser_session(pcm: bytes, meta: str) -> None:
    rust = vocal_analyzer_core.StreamingAnalyzer(json.dumps(CONFIG), clock=lambda: 0.0)
    actual = _outcome(lambda: rust.accept_pcm_json(pcm, meta))
    assert actual == _reference(pcm_key(pcm, meta))


def test_queue_values_are_not_checked_without_a_packet() -> None:
    rust = vocal_analyzer_core.StreamingAnalyzer(json.dumps(CONFIG), clock=lambda: 0.0)
    first, rest = HOP[:8], HOP[8:]
    rust.accept_pcm_json(first, '{"timestamp_s": 0}')
    actual = _outcome(lambda: rust.accept_pcm_json(rest, NO_PACKET_META))
    assert actual == _reference("queue values without a packet") == ["ok", "[]"]


def test_a_count_beyond_64_bits_is_out_of_range() -> None:
    status, text = _reference("count beyond 64 bits")
    assert status == "ok"
    assert json.loads(text)[0]["status"]["queue_depth"] == 10**23
    rust = vocal_analyzer_core.StreamingAnalyzer(json.dumps(CONFIG))
    with pytest.raises(ValueError, match=r"^queue_depth is out of range$"):
        rust.accept_pcm_json(HOP, BEYOND_64_BITS_META)


SAMPLE_CASES = [
    (np.zeros(320, dtype=np.float32), 44_100, 0.0),
    (np.zeros(320, dtype=np.float32), -1, 0.0),
    (np.zeros((2, 160), dtype=np.float32), 16_000, 0.0),
    (np.array([0.1, np.nan], dtype=np.float32), 16_000, 0.0),
    (np.array([np.inf], dtype=np.float64), 16_000, 0.0),
    pytest.param(
        np.array([1e39], dtype=np.float64),
        16_000,
        0.0,
        marks=pytest.mark.filterwarnings("ignore:overflow encountered in cast"),
        id="beyond-float32",
    ),
    (np.zeros(320, dtype=np.float32), 16_000, -0.5),
    (np.zeros(320, dtype=np.float32), 16_000, float("nan")),
    ([0.25] * 400, 16_000, 3.0),
    (np.zeros(0, dtype=np.float32), 16_000, 0.0),
    (np.zeros(320, dtype=np.float32), 16_000.0, 0.0),
    (np.zeros(320, dtype=np.float32), np.float64(16_000), 0.0),
    (np.zeros(320, dtype=np.float32), 16_000.5, 0.0),
    (np.zeros(320, dtype=np.float32), True, 0.0),
    (np.zeros(320, dtype=np.float32), "16000", 0.0),
    (np.zeros(320, dtype=np.float32), None, 0.0),
]


@pytest.mark.parametrize(("samples", "sample_rate_hz", "timestamp_s"), SAMPLE_CASES)
def test_accept_samples_matches_the_analyzer(
    samples: Any, sample_rate_hz: Any, timestamp_s: float
) -> None:
    rust = vocal_analyzer_core.StreamingAnalyzer(json.dumps(SAMPLES_CONFIG), clock=lambda: 0.0)
    actual = _outcome(
        lambda: rust.accept_samples(samples, sample_rate_hz=sample_rate_hz, timestamp_s=timestamp_s)
    )
    assert actual == _reference(samples_key(samples, sample_rate_hz, timestamp_s))


def test_an_error_from_the_clock_propagates() -> None:
    def clock() -> float:
        raise RuntimeError("clock stopped")

    rust = vocal_analyzer_core.StreamingAnalyzer(
        '{"schema_version": "realtime-config-v1"}', clock=clock
    )
    with pytest.raises(RuntimeError, match=r"^clock stopped$"):
        rust.accept_samples(np.zeros(320, dtype=np.float32), sample_rate_hz=16_000, timestamp_s=0.0)
