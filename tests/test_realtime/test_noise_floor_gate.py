"""The adaptive voicing gate learns the room from unvoiced packets only.

Each case runs through both entry points of the core's analyzer: the server's
``CoreStreamingAnalyzer`` and the browser worker's ``accept_pcm_json``, which takes
float32 PCM bytes and returns JSON packets.
"""

from __future__ import annotations

import json
from collections.abc import Callable

import numpy as np
import pytest
import vocal_analyzer_core

from tests.helpers.streaming_audio import chunk_20ms, deterministic_noise, sine_wave
from vocal_analyzer.realtime.core_analyzer import CoreStreamingAnalyzer
from vocal_analyzer.realtime.models import RealtimeConfig

SAMPLE_RATE_HZ = 16_000
CONFIG = RealtimeConfig(sample_rate_hz=SAMPLE_RATE_HZ, enabled_metrics=("levels", "pitch"))

# (timestamp_s, voiced, f0_hz) for every packet of a take.
Packets = list[tuple[float, bool, float | None]]


def _feed_server(samples: np.ndarray) -> Packets:
    analyzer = CoreStreamingAnalyzer(CONFIG)
    out: Packets = []
    offset = 0
    for chunk in chunk_20ms(samples, SAMPLE_RATE_HZ):
        for packet in analyzer.accept_samples(
            chunk, sample_rate_hz=SAMPLE_RATE_HZ, timestamp_s=offset / SAMPLE_RATE_HZ
        ):
            out.append((packet.timestamp_s, packet.frame.voiced, packet.frame.f0_hz))
        offset += len(chunk)
    return out


def _feed_browser(samples: np.ndarray) -> Packets:
    session = vocal_analyzer_core.StreamingAnalyzer(json.dumps(CONFIG.to_dict()))
    out: Packets = []
    offset = 0
    for chunk in chunk_20ms(samples, SAMPLE_RATE_HZ):
        meta = json.dumps({"timestamp_s": offset / SAMPLE_RATE_HZ})
        for packet in json.loads(session.accept_pcm_json(chunk.astype("<f4").tobytes(), meta)):
            frame = packet["frame"]
            out.append((packet["timestamp_s"], frame["voiced"], frame.get("f0_hz")))
        offset += len(chunk)
    return out


BUILDS = pytest.mark.parametrize("feed", [_feed_server, _feed_browser], ids=["server", "browser"])


def _room(duration_s: float) -> np.ndarray:
    # amplitude 3.16e-4 -> RMS -70 dBFS
    return deterministic_noise(
        sample_rate_hz=SAMPLE_RATE_HZ, duration_s=duration_s, amplitude=3.16e-4
    ).samples


def _quiet_note(duration_s: float) -> np.ndarray:
    # amplitude 0.01414 -> RMS 0.01, -40 dBFS
    return sine_wave(
        frequency_hz=180.0,
        sample_rate_hz=SAMPLE_RATE_HZ,
        duration_s=duration_s,
        amplitude=0.01414,
    ).samples


@BUILDS
def test_quiet_note_held_past_the_floor_window_stays_voiced(
    feed: Callable[[np.ndarray], Packets],
) -> None:
    """A -40 dBFS note held 15 s after a -70 dBFS room must not become its own room.

    Before the gate learned only from unvoiced packets, every packet fed the floor history, so 10 s
    into the note the history held only the note, the gate rose to 10 dB above it, and the note read
    unvoiced from about 11 s on.
    """
    packets = feed(np.concatenate([_room(1.0), _quiet_note(15.0)]))

    note_packets = [p for p in packets if p[0] >= 1.5]
    assert note_packets[-1][0] > 15.9
    unvoiced = [t for t, voiced, _ in note_packets if voiced is not True]
    assert unvoiced == []
    off_pitch = [(t, f0) for t, _, f0 in note_packets if f0 is None or abs(f0 - 180.0) > 2.0]
    assert off_pitch == []


@BUILDS
def test_phrases_separated_by_breaths_stay_voiced(
    feed: Callable[[np.ndarray], Packets],
) -> None:
    """Three 6 s notes with 0.5 s of room between them: each note reads voiced."""
    samples = np.concatenate(
        [_room(1.0), _quiet_note(6.0), _room(0.5), _quiet_note(6.0), _room(0.5), _quiet_note(6.0)]
    )
    packets = feed(samples)

    # Note spans start at 1.0, 7.5 and 14.0 s; skip each note's first 0.5 s.
    for start_s in (1.0, 7.5, 14.0):
        note_packets = [p for p in packets if start_s + 0.5 <= p[0] < start_s + 6.0]
        assert len(note_packets) > 200
        assert [t for t, voiced, _ in note_packets if voiced is not True] == []


@BUILDS
def test_take_start_seed_gates_a_room_the_estimator_calls_confident(
    feed: Callable[[np.ndarray], Packets],
) -> None:
    """The first PITCH_WINDOW_S of a take feeds the floor whatever its voicing.

    A steady 95 Hz hum is periodic, so the estimator reads it as a confident pitch
    on every packet that clears the level gate, and voicing cannot keep the opening
    packets out of the floor. A -46 dBFS hum from the first sample must still be
    learned as room and every packet after the 80 ms seed must read unvoiced.
    """
    room = sine_wave(
        frequency_hz=95.0,
        sample_rate_hz=SAMPLE_RATE_HZ,
        duration_s=1.0,
        amplitude=0.0071,  # RMS ~= -46 dBFS: above the -50 absolute floor
    ).samples

    packets = feed(room)

    after_seed = [p for p in packets if p[0] >= 0.08]
    assert len(after_seed) == 46
    assert [t for t, voiced, _ in after_seed if voiced is not False] == []


@BUILDS
def test_a_constant_offset_does_not_hide_a_quiet_note(
    feed: Callable[[np.ndarray], Packets],
) -> None:
    """A sound card that adds a constant 0.01 leaves a -40 dBFS note audible.

    The offset alone has the note's own RMS. Counted as room level it put the gate 10 dB
    above the note, and the whole note read unvoiced.
    """
    samples = np.concatenate([_room(1.0), _quiet_note(2.0)]) + np.float32(0.01)
    packets = feed(samples)

    assert [t for t, voiced, _ in packets if t < 0.9 and voiced] == []
    note = [p for p in packets if p[0] >= 1.5]
    assert len(note) > 70
    assert [t for t, voiced, _ in note if voiced is not True] == []
