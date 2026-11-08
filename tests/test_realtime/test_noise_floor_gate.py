"""The adaptive voicing gate learns the room from unvoiced packets only (#1398).

Each case runs through both builds: the server's ``StreamingAnalyzer`` and the
browser build's ``BrowserRealtimeSession``, which wraps the same analyzer
behind float32 PCM bytes and JSON-shaped packets.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
import pytest

import vocal_analyzer.realtime.analyzer as analyzer_module
from tests.helpers.streaming_audio import chunk_20ms, deterministic_noise, sine_wave
from vocal_analyzer.realtime.analyzer import StreamingAnalyzer
from vocal_analyzer.realtime.browser import BrowserRealtimeSession
from vocal_analyzer.realtime.models import RealtimeConfig
from vocal_analyzer.realtime.pitch import PitchEstimate

SAMPLE_RATE_HZ = 16_000
CONFIG = RealtimeConfig(sample_rate_hz=SAMPLE_RATE_HZ, enabled_metrics=("levels", "pitch"))

# (timestamp_s, voiced, f0_hz) for every packet of a take.
Packets = list[tuple[float, bool, float | None]]


def _feed_server(samples: np.ndarray) -> Packets:
    analyzer = StreamingAnalyzer(CONFIG)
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
    session = BrowserRealtimeSession(CONFIG.to_dict())
    out: Packets = []
    offset = 0
    for chunk in chunk_20ms(samples, SAMPLE_RATE_HZ):
        for packet in session.accept_pcm(
            chunk.astype("<f4").tobytes(), timestamp_s=offset / SAMPLE_RATE_HZ
        ):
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

    Before #1398 every packet fed the floor history, so 10 s into the note the
    history held only the note, the gate rose to 10 dB above it, and the note
    read unvoiced from about 11 s on.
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
    feed: Callable[[np.ndarray], Packets], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first PITCH_WINDOW_S of a take feeds the floor whatever its voicing.

    The stub estimator reports a confident 95 Hz on every packet that clears the
    level gate it is given, so voicing cannot keep the opening packets out of
    the floor. A -46 dBFS room from the first sample must still be learned as
    room and every packet after the 80 ms seed must read unvoiced.
    """

    def confident_95_hz(window: np.ndarray, *, min_rms: float, **_: object) -> PitchEstimate:
        rms = float(np.sqrt(np.mean(np.square(window))))
        voiced = rms > min_rms
        return PitchEstimate(
            f0_hz=95.0 if voiced else None,
            confidence=1.0 if voiced else 0.0,
            voiced=voiced,
            window_duration_s=0.08,
        )

    monkeypatch.setattr(analyzer_module, "estimate_f0", confident_95_hz)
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
