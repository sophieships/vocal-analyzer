"""Write the reference analyzer's packets that the packet-level parity tests compare with.

Run from a clean checkout, with the data and config directories pointed at temporary
ones::

    VOCAL_ANALYZER_DATA_DIR=$(mktemp -d) VOCAL_ANALYZER_CONFIG_DIR=$(mktemp -d) \\
        uv run python -m tests.test_rust_core.generate_packet_fixtures

It runs ``StreamingAnalyzer`` and ``BrowserRealtimeSession`` over the committed inputs
(``replay.INPUTS``) with ``time.perf_counter`` fixed, and writes ``packet_fixture.FIXTURE``:
the commit and versions it ran on, each input's SHA-256, every case's configuration and
packets chunk by chunk, and every tie the recorder marks with its outcomes: the fields
it changes, with their values, for each way it can go (``tie_alternatives``). Ties come
from the recorded run (``analyzer_calls.recorded_calls``), which the resonance-off and
exercise cases share packet for packet, and from the reference's own ``estimate_f0``
calls on the 16 kHz edge signals.
"""

from __future__ import annotations

import itertools
import json
import lzma
import platform
import subprocess
import sys
from collections import defaultdict
from collections.abc import Callable, Iterator
from typing import Any

import numpy as np
import pytest

from tests.test_rust_core import packet_fixture as fixture
from tests.test_rust_core import test_analyzer_edge_parity as edge
from tests.test_rust_core import test_session_parity as sessions
from tests.test_rust_core.analyzer_calls import (
    ENABLED_METRICS,
    Recording,
    exercise_library,
    recorded_calls,
    run_config,
)
from tests.test_rust_core.pitch_trace import trace_estimate_f0
from tests.test_rust_core.replay import (
    REPO,
    ReplayStream,
    chunk_timestamps,
    committed_inputs,
    input_sha256,
    live_streams,
)
from tests.test_rust_core.tie_alternatives import (
    FORCERS,
    Alternatives,
    SibilantLog,
    Ties,
    carries,
    differing,
    estimate_ties,
    forced_packet,
    logging_sibilant_accumulator,
    outcome_fields,
    peak_tie_estimates,
    quality_alternatives,
    score_tie,
    tie_entries,
)
from vocal_analyzer.realtime import analyzer, pitch
from vocal_analyzer.realtime.browser import BrowserRealtimeSession
from vocal_analyzer.realtime.models import RealtimeConfig

# One 80 ms packet whose only tie is the F0's rounding (``fixture_signals._f0_rounding_tie``).
ROUNDING_TIE_CONFIG = RealtimeConfig(
    sample_rate_hz=edge.RATE,
    packet_duration_s=0.08,
    enabled_metrics=("levels", "pitch", "rolling_pitch"),
    exercise=exercise_library(150.0, 180.0, 220.0)["constant-pitch"],
)


def reference_chunks(
    stream: ReplayStream, config: RealtimeConfig, patches: tuple[tuple[Any, str, Any], ...] = ()
) -> list[list[dict[str, Any]]]:
    """The reference's packets for each chunk of ``stream``, with the clock fixed."""
    chunks = []
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(analyzer.time, "perf_counter", lambda: 1.0)
        for target, name, value in patches:
            patch.setattr(target, name, value)
        live = analyzer.StreamingAnalyzer(config)
        for chunk, timestamp_s in zip(stream.chunks(), chunk_timestamps(stream), strict=True):
            packets = live.accept_samples(
                chunk, sample_rate_hz=stream.sample_rate_hz, timestamp_s=timestamp_s
            )
            chunks.append([packet.to_dict() for packet in packets])
    return chunks


def _sibilant_alternatives(
    log: SibilantLog, index: int, through: int, packet: dict[str, Any]
) -> Alternatives:
    reference, others = peak_tie_estimates(log, index, through)
    assert reference == packet["sibilants"]
    return differing({"sibilants": reference}, [{"sibilants": other} for other in others])


def recorded_ties(
    recording: Recording,
    stream: ReplayStream,
    packets: list[dict[str, Any]],
    log: SibilantLog,
    tolerance: float,
) -> Ties:
    """Per tied packet of the recorded run, each tie and its alternatives."""
    bounds = recording.packet_bounds[stream.name]
    first = bounds[0]
    assert len(log.calls) == bounds[-1]["sibilant_frames"] - first["sibilant_frames"]
    chunks = list(zip(stream.chunks(), chunk_timestamps(stream), strict=True))
    config = run_config(stream.sample_rate_hz)
    ties: Ties = {}
    for index, (start, stop) in enumerate(itertools.pairwise(bounds)):
        packet = packets[index]
        found: dict[str, list[Alternatives | None]] = defaultdict(list)
        earlier = recording.estimates[first["estimates"] : start["estimates"]]
        analyzer_calls = sum(call.site == "analyzer" for call in earlier)
        for call in recording.estimates[start["estimates"] : stop["estimates"]]:
            for kind in estimate_ties(call.site, call.trace):
                if call.site == "analyzer" and kind in FORCERS:
                    rate = stream.sample_rate_hz
                    other = forced_packet(chunks, rate, config, index, analyzer_calls, kind)
                    found[kind].append(differing(packet, [other]))
                else:
                    found[kind].append(None)
            analyzer_calls += call.site == "analyzer"
        periodicity = recording.periodicity[start["periodicity"] : stop["periodicity"]]
        if any(item.trace.threshold_tie for item in periodicity):
            found["frame periodicity"].append(None)
        octave = recording.lower_octave[start["lower_octave"] : stop["lower_octave"]]
        if any(item.trace.unsettled for item in octave):
            found["lower-octave support"].append(None)
        quality_calls = recording.quality[start["quality"] : stop["quality"]]
        # ``tie_alternatives.JOINT`` pairs a quality rounding tie with the valid-bin tie
        # of the same call.
        assert sum(any(call.trace.ties.values()) for call in quality_calls) <= 1, index
        for quality_call in quality_calls:
            for decision, count in quality_call.trace.ties.items():
                if count:
                    kind = f"quality {decision}"
                    found[kind].append(quality_alternatives(kind, quality_call.trace))
        frames = range(start["sibilant_frames"], stop["sibilant_frames"])
        for frame_index in frames:
            frame = recording.sibilants.frames[frame_index]
            trace_decision = frame.decision
            verdict = trace_decision is not None and (
                trace_decision.verdict_tie or trace_decision.zero_bin_ties
            )
            if frame.view_tied or verdict:
                found["sibilant frame"].append(None)
            elif frame.peak_ties:
                local = frame_index - first["sibilant_frames"]
                through = frames.stop - 1 - first["sibilant_frames"]
                found["sibilant frame"].append(_sibilant_alternatives(log, local, through, packet))
        for row in recording.resonance.rows[start["resonance_rows"] : stop["resonance_rows"]]:
            if row.pitch_unsettled:
                found["resonance row voicing"].append(None)
            if row.formant_call is not None:
                trace = recording.resonance.formant_calls[row.formant_call].trace
                if sum(trace.ties.values()) or any(trace.verdict_ties):
                    found["resonance row formants"].append(None)
        if score_tie(packet, tolerance):
            found["exercise within target"].append(None)
        if found:
            ties[index] = tie_entries(found, packet)
    return ties


def _stream_entry(
    stream: ReplayStream, chunks: list[list[dict[str, Any]]], ties: Ties
) -> dict[str, Any]:
    packets = [packet for chunk in chunks for packet in chunk]
    return {
        "input_sha256": input_sha256(stream.samples, stream.chunk_sizes),
        "chunks": chunks,
        "ties": {str(index): entries for index, entries in ties.items()},
        "carries": carries(ties, packets),
    }


def _shares_fed_sections(
    ties: Ties, case: list[dict[str, Any]], base: list[dict[str, Any]]
) -> None:
    """A derived case's tied packets agree with the recorded run's in every section their
    ties' outcomes reach, so the recorded outcomes hold for them."""
    for index, entries in ties.items():
        for tie in entries:
            for name in outcome_fields(tie["alternatives"]):
                section = name.partition(".")[0]
                assert case[index][section] == base[index][section], (index, name)


def _metrics_config(**changes: Any) -> Callable[[int], RealtimeConfig]:
    def config_for(rate: int) -> RealtimeConfig:
        return RealtimeConfig(sample_rate_hz=rate, enabled_metrics=ENABLED_METRICS, **changes)

    return config_for


def analyzer_cases() -> dict[str, Any]:
    streams = live_streams()
    recording = recorded_calls()
    recorded: dict[str, tuple[list[dict[str, Any]], Ties]] = {}
    cases: dict[str, Any] = {}

    def add(name: str, chosen: list[ReplayStream], config_for: Any, tied: bool) -> None:
        entry: dict[str, Any] = {"configs": {}, "streams": {}}
        for stream in chosen:
            config = config_for(stream.sample_rate_hz)
            entry["configs"][str(stream.sample_rate_hz)] = config.to_dict()
            tolerance = config.exercise.tolerance if config.exercise is not None else 1.0
            entry["tolerance"] = tolerance
            ties: Ties = {}
            if name == "recorded run":
                log = SibilantLog()
                accumulator = logging_sibilant_accumulator(log)
                chunks = reference_chunks(
                    stream, config, ((analyzer, "StreamingSibilantAccumulator", accumulator),)
                )
                packets = [packet for chunk in chunks for packet in chunk]
                without_latency = [
                    {
                        **p,
                        "status": {
                            k: v for k, v in p["status"].items() if k != "analysis_latency_ms"
                        },
                    }
                    for p in packets
                ]
                assert without_latency == recording.packets[stream.name]
                ties = recorded_ties(recording, stream, packets, log, tolerance)
                recorded[stream.name] = (packets, ties)
            else:
                chunks = reference_chunks(stream, config)
                packets = [packet for chunk in chunks for packet in chunk]
                if tied:
                    base, ties = recorded[stream.name]
                    assert len(packets) == len(base)
                    _shares_fed_sections(ties, packets, base)
                    assert not any(score_tie(packet, tolerance) for packet in packets)
            entry["streams"][stream.name] = _stream_entry(stream, chunks, ties)
        cases[name] = entry

    add("recorded run", streams, run_config, True)
    add("resonance off", streams, lambda rate: RealtimeConfig(sample_rate_hz=rate), True)
    add("0.5 s packets", streams, _metrics_config(packet_duration_s=0.5), False)
    one_second = _metrics_config(packet_duration_s=1.0, rolling_window_s=1.0)
    add("1.0 s packets", streams, one_second, False)
    twenty_ms_48k = [stream for stream in streams if stream.name.endswith("-48000-20ms")]
    for exercise in exercise_library(150.0, 180.0, 220.0).values():
        add(exercise.id, twenty_ms_48k, _metrics_config(exercise=exercise), True)
    return cases


def stereo_case() -> dict[str, Any]:
    entry: dict[str, Any] = {"configs": {}, "streams": {}}
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(analyzer.time, "perf_counter", lambda: 1.0)
        for stream in [stream for stream in live_streams() if stream.name.endswith("-20ms")]:
            config = run_config(stream.sample_rate_hz).to_dict() | {"channel_count": 2}
            entry["configs"][str(stream.sample_rate_hz)] = config
            reference = BrowserRealtimeSession(config)
            exercise = reference.config.exercise
            assert exercise is not None
            entry["tolerance"] = exercise.tolerance
            chunks = []
            for index, (chunk, timestamp_s) in enumerate(
                zip(stream.chunks(), chunk_timestamps(stream), strict=True)
            ):
                pcm, meta = edge._stereo(chunk), edge._meta(index, timestamp_s)
                chunks.append(json.loads(reference.accept_pcm_json(pcm, meta)))
            entry["streams"][stream.name] = _stream_entry(stream, chunks, {})
    return entry


def _edge_chunks(
    signal: np.ndarray, config: RealtimeConfig, clock: Callable[[], float] = lambda: 1.0
) -> Iterator[tuple[list[dict[str, Any]], set[str], int]]:
    """Per packet-long chunk: the reference's packets, the ties its analyzer
    ``estimate_f0`` calls mark, and how many calls came before the chunk."""
    calls: list[set[str]] = []

    def estimate_f0(samples: np.ndarray, **kwargs: Any) -> pitch.PitchEstimate:
        expected = pitch.estimate_f0(samples, **kwargs)
        trace = trace_estimate_f0(samples, **kwargs)
        assert trace.result == expected
        calls.append(estimate_ties("analyzer", trace))
        return expected

    hop = round(edge.RATE * config.packet_duration_s)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(analyzer.time, "perf_counter", clock)
        patch.setattr(analyzer, "estimate_f0", estimate_f0)
        reference = analyzer.StreamingAnalyzer(config)
        for start in range(0, len(signal), hop):
            before = len(calls)
            chunk = signal[start : start + hop]
            packets = reference.accept_samples(
                chunk, sample_rate_hz=edge.RATE, timestamp_s=start / edge.RATE
            )
            yield [packet.to_dict() for packet in packets], set().union(*calls[before:]), before


def pitch_config(packet_duration_s: float) -> RealtimeConfig:
    """The edge signals' settings: 16 kHz, levels and pitch."""
    return RealtimeConfig(
        sample_rate_hz=edge.RATE,
        enabled_metrics=("levels", "pitch"),
        packet_duration_s=packet_duration_s,
    )


def edge_case(signal: np.ndarray, config: RealtimeConfig) -> dict[str, Any]:
    """One 16 kHz signal in packet-long chunks: the packets, and each analyzer tie with
    the packet of a rerun that forces it the other way."""
    hop = round(edge.RATE * config.packet_duration_s)
    chunk_list = [(signal[s : s + hop], s / edge.RATE) for s in range(0, len(signal), hop)]
    chunks: list[list[dict[str, Any]]] = []
    ties: Ties = {}
    for packets, marked, call in _edge_chunks(signal, config):
        index = sum(len(chunk) for chunk in chunks)
        found: dict[str, list[Alternatives | None]] = defaultdict(list)
        for kind in marked:
            assert len(packets) == 1, "a tie in a chunk of several packets"
            if kind in FORCERS:
                other = forced_packet(chunk_list, edge.RATE, config, index, call, kind)
                found[kind].append(differing(packets[0], [other]))
            else:
                found[kind].append(None)
        if found:
            ties[index] = tie_entries(found, packets[0])
        chunks.append(packets)
    tolerance = config.exercise.tolerance if config.exercise is not None else 1.0
    return {
        "config": config.to_dict(),
        "tolerance": tolerance,
        "input_sha256": input_sha256(signal),
        "chunks": chunks,
        "ties": {str(index): entries for index, entries in ties.items()},
        "carries": carries(ties, [p for chunk in chunks for p in chunk]),
    }


def edge_cases() -> dict[str, Any]:
    inputs = committed_inputs()
    cases = {
        f"limit: {name}": edge_case(inputs[f"limit: {name}"], pitch_config(duration))
        for name, (duration, _times, _readings) in edge.LIMITS.items()
    }
    for side in ("at", "below"):
        cases[f"standalone: {side}"] = edge_case(inputs[f"standalone: {side}"], pitch_config(0.08))
    cases["f0 rounding tie"] = edge_case(inputs["f0 rounding tie"], ROUNDING_TIE_CONFIG)
    seconds = iter([0.0, 0.0012345, 0.0, 0.0000625, 0.0, 0.0001875, 0.0, 0.0020005])
    silence = np.zeros(1280, dtype=np.float32)
    latency = [
        p for p, _ties, _ in _edge_chunks(silence, pitch_config(0.02), lambda: next(seconds))
    ]
    cases["latency clock"] = {"config": pitch_config(0.02).to_dict(), "chunks": latency}
    return cases


def _outcome(call: Callable[[], Any]) -> list[str]:
    try:
        return ["ok", call()]
    except (TypeError, ValueError) as error:
        return ["error", str(error)]


def _pcm_outcome(pcm: Any, meta: str) -> list[str]:
    session = BrowserRealtimeSession(sessions.CONFIG)
    return _outcome(lambda: session.accept_pcm_json(pcm, meta))


def _samples_outcome(samples: Any, rate: Any, timestamp_s: Any) -> list[str]:
    live = analyzer.StreamingAnalyzer(analyzer.RealtimeConfig.from_dict(sessions.SAMPLES_CONFIG))

    def accept() -> str:
        packets = live.accept_samples(samples, sample_rate_hz=rate, timestamp_s=timestamp_s)
        return json.dumps([packet.to_dict() for packet in packets], allow_nan=False)

    with np.errstate(over="ignore"):
        return _outcome(accept)


def session_outcomes() -> dict[str, list[str]]:
    """The reference's outcome for each of ``test_session_parity``'s inputs, by key."""
    outcomes: dict[str, list[str]] = {}
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(analyzer.time, "perf_counter", lambda: 1.0)
        for pcm, meta in sessions.PCM_CASES:
            outcomes[sessions.pcm_key(pcm, meta)] = _pcm_outcome(pcm, meta)
        for case in sessions.SAMPLE_CASES:
            samples, rate, timestamp_s = getattr(case, "values", case)
            key = sessions.samples_key(samples, rate, timestamp_s)
            outcomes[key] = _samples_outcome(samples, rate, timestamp_s)
        session = BrowserRealtimeSession(sessions.CONFIG)
        first, rest = sessions.HOP[:8], sessions.HOP[8:]
        session.accept_pcm_json(first, '{"timestamp_s": 0}')
        outcomes["queue values without a packet"] = _outcome(
            lambda: session.accept_pcm_json(rest, sessions.NO_PACKET_META)
        )
        session = BrowserRealtimeSession(sessions.CONFIG)
        outcomes["count beyond 64 bits"] = _outcome(
            lambda: session.accept_pcm_json(sessions.HOP, sessions.BEYOND_64_BITS_META)
        )
    return outcomes


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=REPO, check=True, capture_output=True, text=True
    ).stdout.strip()


def main() -> None:
    output = fixture.FIXTURE.relative_to(REPO).as_posix()
    dirty = [line for line in _git("status", "--porcelain").splitlines() if line[3:] != output]
    if dirty:
        sys.exit(f"commit first; the fixture records the commit it ran on:\n{chr(10).join(dirty)}")
    document = {
        "generated_by": {
            "commit": _git("rev-parse", "HEAD"),
            "numpy": np.__version__,
            "python": platform.python_version(),
            "platform": platform.platform(),
        },
        "analyzer": analyzer_cases(),
        "stereo": stereo_case(),
        "edges": edge_cases(),
        "sessions": session_outcomes(),
    }
    text = json.dumps(document, allow_nan=False, separators=(",", ":"))
    fixture.FIXTURE.parent.mkdir(parents=True, exist_ok=True)
    fixture.FIXTURE.write_bytes(lzma.compress(text.encode(), preset=9 | lzma.PRESET_EXTREME))
    size = fixture.FIXTURE.stat().st_size
    print(f"{fixture.FIXTURE}: {len(text):,} bytes of JSON, {size:,} on disk")


if __name__ == "__main__":
    main()
