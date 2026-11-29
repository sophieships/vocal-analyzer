"""The WebAssembly build of the Rust core computes the same bits as the native build.

Both builds use only basic IEEE float64 operations, which every target rounds alike,
and the ``libm`` crate's transcendental functions, which are plain Rust; Rust never
fuses a multiply and an add on its own. The WebAssembly side runs in node through
``web/vocal-core/vocal-core.ts``, the loader the browser uses.

The live sessions compare ``accept_pcm_json``'s text, byte for byte, with both latency
clocks fixed at 0 ms: every live replay stream in mono and in stereo, in 20 ms and
awkward chunks, with every metric and an exercise (``run_config``) and the queue metadata
cycling; each configuration of ``test_config_parity.py``'s table, normalized or rejected;
and the session errors of ``test_session_parity.py``. Chunks of five packets compare
again with a clock whose nth reading is n * n ms on both sides, so each packet's latency
comes from its own two readings. One session keeps the loader's default
``performance.now()`` clock.

A clock that frees or feeds its own session is refused, and the call goes on unharmed. A
clock that throws, 3,000 times, leaves the session as the native binding leaves it, and a
NaN reading fails the call with the native binding's message. A reading that throws counts
as 0 ms on both sides, so a voiced call of five packets whose start or end reading throws
stops at the same packet, and the calls after it give the same bytes. Each call rethrows
the first exception its clock threw, also when that clock ran another session's failing
call in between. The memory test runs one
session for 300 s of a voiced signal and requires the linear memory, which grows in 64
KiB pages and never shrinks, and the module's live heap allocations, counted by its
allocator, to be the same at 60 s and 300 s, read between two successful calls of a run
that rejects none. A session created and freed once, and 100
times, leaves the allocations the module held before the first one: none.
"""

from __future__ import annotations

import itertools
import json
import math
import os
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np
import pytest
import vocal_analyzer_core

from tests.test_rust_core import test_config_parity, test_session_parity
from tests.test_rust_core.analyzer_config import run_config
from tests.test_rust_core.replay import (
    REPO,
    ReplayStream,
    chunk_timestamps,
    live_streams,
    replay_streams,
    rust_decimate,
)
from tests.test_rust_core.test_analyzer_edge_parity import _meta, _stereo

pytestmark = pytest.mark.xdist_group("rust-core-wasm")

STREAMS = replay_streams()
RUNNER = Path(__file__).with_name("wasm_decimate.ts")
ANALYZER_RUNNER = Path(__file__).with_name("wasm_analyzer.ts")
WASM = Path(
    os.environ.get(
        "VOCAL_CORE_WASM",
        REPO / "rust/target/wasm32-unknown-unknown/release/vocal_core_wasm.wasm",
    )
)


def _node() -> str:
    node = shutil.which("node")
    if node is None or not WASM.is_file():
        missing = "node" if node is None else f"{WASM} (make rust-wasm)"
        if os.environ.get("VOCAL_REQUIRE_RUST_CORE") == "1":
            pytest.fail(f"VOCAL_REQUIRE_RUST_CORE=1, but {missing} is missing.", pytrace=False)
        pytest.skip(f"{missing} is missing")
    return node


@pytest.fixture(scope="module")
def wasm_outputs(tmp_path_factory: pytest.TempPathFactory) -> dict[str, np.ndarray]:
    node = _node()
    directory = tmp_path_factory.mktemp("wasm-decimate")
    manifest = []
    for index, stream in enumerate(STREAMS):
        input_path = directory / f"{index}.in.f32"
        stream.samples.astype("<f4").tofile(input_path)
        manifest.append(
            {
                "input": str(input_path),
                "output": str(directory / f"{index}.out.f32"),
                "sourceRateHz": stream.sample_rate_hz,
                "chunkSizes": list(stream.chunk_sizes),
            }
        )
    manifest_path = directory / "manifest.json"
    manifest_path.write_text(json.dumps(manifest))
    subprocess.run(
        [node, str(RUNNER), str(WASM), str(manifest_path)], check=True, cwd=REPO, timeout=300
    )
    return {
        stream.name: np.fromfile(directory / f"{index}.out.f32", dtype="<f4")
        for index, stream in enumerate(STREAMS)
    }


@pytest.mark.parametrize("stream", STREAMS, ids=[stream.name for stream in STREAMS])
def test_webassembly_decimator_output_is_bit_identical_to_native(
    stream: ReplayStream, wasm_outputs: dict[str, np.ndarray]
) -> None:
    native = np.concatenate(rust_decimate(stream))
    assert wasm_outputs[stream.name].tobytes() == native.astype("<f4").tobytes()


class Session(NamedTuple):
    name: str
    config: str
    frames: list[tuple[bytes, str]]
    # Per frame, the readings of its call that throw under the "failing" clock.
    throws: tuple[tuple[int, ...], ...] = ()


def _stream_session(stream: ReplayStream, channel_count: int) -> Session:
    config = run_config(stream.sample_rate_hz).to_dict() | {"channel_count": channel_count}
    chunks = zip(stream.chunks(), chunk_timestamps(stream), strict=True)
    frames = [
        (_stereo(chunk) if channel_count == 2 else chunk.astype("<f4").tobytes(), _meta(i, t))
        for i, (chunk, t) in enumerate(chunks)
    ]
    return Session(f"{stream.name}-{channel_count}ch", json.dumps(config), frames)


def _sessions() -> list[Session]:
    streams = live_streams()
    configs = [
        *test_config_parity.TOP_LEVEL,
        *test_config_parity.EXERCISES,
        *test_config_parity.SEQUENCES,
    ]
    session_config = json.dumps(test_session_parity.CONFIG)
    hop = test_session_parity.HOP
    big_count = json.dumps({"timestamp_s": 0, "queue_depth": 10**23})
    return [
        *(_stream_session(stream, 1) for stream in streams),
        *(_stream_session(stream, 2) for stream in streams),
        *(Session(f"config-{i}", text, []) for i, text in enumerate(configs)),
        *(
            Session(f"pcm-{i}", session_config, [frame])
            for i, frame in enumerate(test_session_parity.PCM_CASES)
        ),
        Session("pcm-big-count", session_config, [(hop, big_count)]),
        Session(
            "pcm-no-packet",
            session_config,
            [
                (hop[:8], '{"timestamp_s": 0}'),
                (hop[8:], '{"timestamp_s": 0.0001, "queue_depth": -1}'),
            ],
        ),
    ]


SESSIONS = _sessions()


def _run(mode: str, directory: Path, payload: str) -> Any:
    input_path, output_path = directory / f"{mode}.in", directory / f"{mode}.out.json"
    input_path.write_text(payload)
    command = [_node(), str(ANALYZER_RUNNER), mode, str(WASM), str(input_path)]
    subprocess.run([*command, str(output_path)], check=True, cwd=REPO, timeout=600)
    return json.loads(output_path.read_text())


def _run_sessions(
    directory: Path, sessions: list[Session], clock: str = "fixed"
) -> list[dict[str, Any]]:
    manifest = []
    for index, session in enumerate(sessions):
        pcm_path = directory / f"{index}.pcm"
        pcm_path.write_bytes(b"".join(pcm for pcm, _ in session.frames))
        frames = [
            {"bytes": len(pcm), "meta": meta, "throws": list(throws)}
            for (pcm, meta), throws in itertools.zip_longest(
                session.frames, session.throws, fillvalue=()
            )
        ]
        manifest.append({"config": session.config, "pcm": str(pcm_path), "frames": frames})
    return _run("sessions", directory, json.dumps({"clock": clock, "sessions": manifest}))


def _squares() -> Callable[[], float]:
    """The runner's "squares" clock: the nth reading is n * n ms."""
    readings = itertools.count()
    return lambda: float(next(readings) ** 2)


def _native(session: Session, clock: Callable[[], float] = lambda: 0.0) -> dict[str, Any]:
    """What the binding gives for ``session``, in the runner's form."""
    try:
        rust = vocal_analyzer_core.StreamingAnalyzer(session.config, clock=clock)
    except ValueError as error:
        return {"config": {"error": str(error)}, "frames": []}
    frames = []
    for pcm, meta in session.frames:
        try:
            frames.append({"ok": rust.accept_pcm_json(pcm, meta)})
        except ValueError as error:
            frames.append({"error": str(error)})
    config = vocal_analyzer_core.normalize_realtime_config(session.config)
    return {"config": {"ok": config}, "frames": frames}


@pytest.fixture(scope="module")
def wasm_sessions(tmp_path_factory: pytest.TempPathFactory) -> dict[str, dict[str, Any]]:
    outputs = _run_sessions(tmp_path_factory.mktemp("wasm-sessions"), SESSIONS)
    return {session.name: output for session, output in zip(SESSIONS, outputs, strict=True)}


@pytest.mark.parametrize("session", SESSIONS, ids=[session.name for session in SESSIONS])
def test_webassembly_session_responses_are_byte_identical_to_native(
    session: Session, wasm_sessions: dict[str, dict[str, Any]]
) -> None:
    assert wasm_sessions[session.name] == _native(session)


def test_the_sessions_cover_packets_and_both_outcomes() -> None:
    outcomes = [_native(session) for session in SESSIONS]
    configs = {next(iter(output["config"])) for output in outcomes}
    frames = {next(iter(frame)) for output in outcomes for frame in output["frames"]}
    assert configs == frames == {"ok", "error"}


def test_the_default_clock_gives_a_finite_non_negative_latency(tmp_path: Path) -> None:
    stream = next(stream for stream in live_streams() if stream.name == "vowel-180-48000-20ms")
    [output] = _run_sessions(tmp_path, [_stream_session(stream, 1)], "real")
    packets = [packet for frame in output["frames"] for packet in json.loads(frame["ok"])]
    assert len(packets) == 50
    latencies = [packet["status"]["analysis_latency_ms"] for packet in packets]
    assert all(math.isfinite(latency) and latency >= 0 for latency in latencies)
    # The fixed clock gives 0.0 everywhere; a packet takes milliseconds in WebAssembly.
    assert any(latency > 0 for latency in latencies)


def _multi_packet_session(stream: ReplayStream, channel_count: int) -> Session:
    """``stream`` in chunks of five packets (100 ms), so one call reads the clock ten times."""
    config = run_config(stream.sample_rate_hz).to_dict() | {"channel_count": channel_count}
    size = stream.sample_rate_hz // 10
    frames = []
    for index, start in enumerate(range(0, len(stream.samples), size)):
        chunk = stream.samples[start : start + size]
        pcm = _stereo(chunk) if channel_count == 2 else chunk.astype("<f4").tobytes()
        frames.append((pcm, _meta(index, start / stream.sample_rate_hz)))
    return Session(f"{stream.name}-{channel_count}ch-100ms", json.dumps(config), frames)


def test_each_packet_of_a_call_reads_its_own_clock_pair(tmp_path: Path) -> None:
    names = {"vowel-180-48000-20ms", "cmu-slt-a0001-44100-20ms", "jfk-48000-20ms"}
    streams = [stream for stream in live_streams() if stream.name in names]
    sessions = [
        _multi_packet_session(stream, channels) for stream in streams for channels in (1, 2)
    ]
    outputs = _run_sessions(tmp_path, sessions, "squares")
    for session, output in zip(sessions, outputs, strict=True):
        assert output == _native(session, _squares()), session.name
    # Readings 2k and 2k + 1 give packet k a latency of 4k + 1 ms, counted across calls.
    first = [json.loads(frame["ok"]) for frame in outputs[0]["frames"][:2]]
    latencies = [packet["status"]["analysis_latency_ms"] for call in first for packet in call]
    assert latencies == [1.0, 5.0, 9.0, 13.0, 17.0, 21.0, 25.0, 29.0, 33.0, 37.0]


def _native_failing(session: Session) -> dict[str, Any]:
    """The runner's "failing" clock on the binding: reading n is 100 + n ms, except the
    readings of each call that its frame lists, which raise ``RuntimeError("clock-<k>")``."""
    readings = itertools.count()
    call: dict[str, Any] = {}

    def clock() -> float:
        n, k = next(readings), call["reads"]
        call["reads"] += 1
        if k in call["throws"]:
            raise RuntimeError(f"clock-{k}")
        return 100.0 + n

    rust = vocal_analyzer_core.StreamingAnalyzer(session.config, clock=clock)
    frames = []
    for (pcm, meta), throws in itertools.zip_longest(session.frames, session.throws, fillvalue=()):
        call.update(reads=0, throws=throws)
        try:
            result = {"ok": rust.accept_pcm_json(pcm, meta)}
        except (RuntimeError, ValueError) as error:
            result = {"error": str(error)}
        frames.append(result | {"reads": call["reads"]})
    config = vocal_analyzer_core.normalize_realtime_config(session.config)
    return {"config": {"ok": config}, "frames": frames}


def _failing_end_reading_sessions() -> list[Session]:
    """A voiced chirp with every metric: 50 calls of one packet, a call of five packets whose
    clock throws at reading 0, 1, 3 or 9 of that call, then ten calls of one packet."""
    rate = 48_000
    t = np.arange(65 * 960) / rate
    signal = (0.3 * np.sin(2 * np.pi * (180 * t + 15 * t * t))).astype("<f4")
    starts = [*range(0, 50 * 960, 960), 50 * 960, *range(55 * 960, 65 * 960, 960)]
    sizes = [*[960] * 50, 5 * 960, *[960] * 10]
    frames = [
        (signal[start : start + size].tobytes(), json.dumps({"timestamp_s": start / rate}))
        for start, size in zip(starts, sizes, strict=True)
    ]
    config = json.dumps(run_config(rate).to_dict())
    return [
        Session(f"throw-{reading}", config, frames, ((),) * 50 + ((reading,),))
        for reading in (0, 1, 3, 9)
    ]


def test_a_failed_clock_reading_stops_the_call_where_native_stops_it(tmp_path: Path) -> None:
    sessions = _failing_end_reading_sessions()
    outputs = _run_sessions(tmp_path, sessions, "failing")
    for session, output in zip(sessions, outputs, strict=True):
        assert output == _native_failing(session), session.name
    # A failed reading counts as 0 ms. Packet k reads 2k and 2k + 1, so a failed end reading
    # makes that packet's latency negative, which ends the call; a failed start does not.
    assert [output["frames"][50] for output in outputs] == [
        {"error": "clock-0", "reads": 10},
        {"error": "clock-1", "reads": 2},
        {"error": "clock-3", "reads": 4},
        {"error": "clock-9", "reads": 10},
    ]
    following = [json.loads(frame["ok"]) for frame in outputs[1]["frames"][51:]]
    assert [call[0]["packet_index"] for call in following] == list(range(55, 65))
    assert all(call[0]["frame"]["voiced"] for call in following)


NO_METRICS = json.dumps(
    {**test_config_parity.SCHEMA, "sample_rate_hz": 48_000, "enabled_metrics": []}
)
SILENCE = bytes(960 * 4)


def _native_clock_errors() -> tuple[int, str, str]:
    reading: float | None = None

    def clock() -> float:
        if reading is None:
            raise RuntimeError("clock stopped")
        return reading

    rust = vocal_analyzer_core.StreamingAnalyzer(NO_METRICS, clock=clock)
    errors = 0
    for index in range(3000):
        with pytest.raises(RuntimeError, match=r"^clock stopped$"):
            rust.accept_pcm_json(SILENCE, json.dumps({"timestamp_s": index * 0.02}))
        errors += 1
    reading = 0.0
    recovered = rust.accept_pcm_json(SILENCE, '{"timestamp_s": 60}')
    reading = math.nan
    with pytest.raises(ValueError, match="not JSON compliant") as nan:
        rust.accept_pcm_json(SILENCE, '{"timestamp_s": 60.02}')
    return errors, recovered, str(nan.value)


def test_a_throwing_clock_fails_each_call_and_the_session_recovers(tmp_path: Path) -> None:
    report = _run("clock-errors", tmp_path, NO_METRICS)
    errors, recovered, nan = _native_clock_errors()
    assert report["errors"] == {"clock stopped": errors} == {"clock stopped": 3000}
    assert report["recovered"] == {"ok": recovered}
    assert [packet["packet_index"] for packet in json.loads(recovered)] == [3000]
    # A NaN reading fails where the packet is written, as allow_nan=False does.
    assert (
        report["nan"]
        == {"error": nan}
        == {"error": "Out of range float values are not JSON compliant"}
    )


def test_a_clock_cannot_free_or_feed_its_own_session(tmp_path: Path) -> None:
    report = _run("reentry", tmp_path, NO_METRICS)
    native = vocal_analyzer_core.StreamingAnalyzer(NO_METRICS, clock=lambda: 0.0)
    outer = native.accept_pcm_json(SILENCE, '{"timestamp_s": 0}')
    following = native.accept_pcm_json(SILENCE, '{"timestamp_s": 0.02}')
    refused = "This live session is inside acceptPcmJson; {} after that call returns."
    assert report == {
        "free": {
            "inner": {"error": refused.format("free it")},
            "outer": {"ok": outer},
            "next": {"ok": following},
            "freed": {"ok": "freed"},
        },
        "accept": {
            "inner": {"error": refused.format("call acceptPcmJson again")},
            "outer": {"ok": outer},
            "next": {"ok": following},
            "freed": {"ok": "freed"},
        },
    }


def _native_clock_identity() -> dict[str, Any]:
    """The runner's "clock-identity" mode on the binding."""
    clocks: dict[str, Callable[[], float]] = {}

    def session(name: str) -> vocal_analyzer_core.StreamingAnalyzer:
        return vocal_analyzer_core.StreamingAnalyzer(NO_METRICS, clock=lambda: clocks[name]())

    first_reads = itertools.count(1)

    def twice() -> float:
        raise RuntimeError("first" if next(first_reads) == 1 else "second")

    clocks["first"] = twice
    first = _outcome(session("first"), 0)
    outer, inner = session("outer"), session("inner")
    outer_reads = itertools.count(1)
    nested: dict[str, Any] = {}

    def outer_clock() -> float:
        read = next(outer_reads)
        if read == 1:
            raise RuntimeError("outer")
        if read == 2:
            nested["inner"] = _outcome(inner, 0)
        return 0.0

    def inner_clock() -> float:
        raise RuntimeError("inner")

    clocks.update(outer=outer_clock, inner=inner_clock)
    nested["outer"] = _outcome(outer, 0)
    clocks.update(outer=lambda: 0.0, inner=lambda: 0.0)
    nested["next"] = [_outcome(entry, 0.02) for entry in (outer, inner)]
    return {"first": first, "nested": nested}


def _outcome(session: vocal_analyzer_core.StreamingAnalyzer, timestamp_s: float) -> dict[str, str]:
    try:
        return {"ok": session.accept_pcm_json(SILENCE, json.dumps({"timestamp_s": timestamp_s}))}
    except RuntimeError as error:
        return {"error": str(error)}


def test_each_call_rethrows_the_first_exception_of_its_own_clock(tmp_path: Path) -> None:
    report = _run("clock-identity", tmp_path, NO_METRICS)
    native = _native_clock_identity()
    assert report == native
    assert report["first"] == {"error": "first"}
    assert report["nested"]["inner"] == {"error": "inner"}
    assert report["nested"]["outer"] == {"error": "outer"}
    assert [list(outcome) for outcome in report["nested"]["next"]] == [["ok"], ["ok"]]


def test_a_live_session_stops_allocating_by_60_seconds(tmp_path: Path) -> None:
    report = _run("memory", tmp_path, json.dumps(run_config(48_000).to_dict()))
    print("memory", report)
    assert report["packets"] == 15_000
    assert report["after_300_s"] == report["after_60_s"]


def test_freeing_a_session_releases_its_allocations(tmp_path: Path) -> None:
    report = _run("cycles", tmp_path, json.dumps(run_config(48_000).to_dict()))
    print("cycles", report)
    # The linear memory grows for the first session and never shrinks, so only the
    # allocations compare with the reading before it.
    none = {"allocations": 0, "allocated_bytes": 0}
    for key in ("before", "after_1", "after_100"):
        assert {name: report[key][name] for name in none} == none, key
    assert report["after_100"]["memory"] == report["after_1"]["memory"]
