"""Replay each stream as the app heard it, then take one number per reading and meter.

A stream runs through the analyzers without a break. The resonance scale keeps evidence from the
previous line across a short pause, so separate clips would give numbers nobody saw.
"""

from __future__ import annotations

import hashlib
import json
from collections import deque
from dataclasses import dataclass
from math import log, log2

import numpy as np
import vocal_analyzer_core as core

from benchmarks.experiments.microphone_session.rules import FAKES, READINGS, Pair
from benchmarks.experiments.microphone_session.store import Reading, Session

PACKETS_PER_S = 50
ANALYSIS_RATE_HZ = 16_000
# Practice's resonance readout (web/app/practice/live-feed.ts, practice-logic.ts).
GAUGE_VOICED_MS = 3_000
GAUGE_MIN_SAMPLES = 5
ONSET_PACKETS = 2

SETTLED_PACKETS = 3 * PACKETS_PER_S
MIN_SHOWN_PACKETS = PACKETS_PER_S
MIN_VOICED_S = 4.0
MIN_PAIR_SHARE = 0.6
MIN_SNR_DB = 15.0
MAX_CLIPPED = 0.01
MAX_FAR_PITCH = 0.2
FAR_PITCH_ST = 7.0
TREBLE_SPLIT_HZ = 2_000.0
LOG_METERS = ("gauge", "narrow", "scale", "pitch")


def live_config(rate: int) -> dict[str, object]:
    return {
        "schema_version": "realtime-config-v1",
        "sample_rate_hz": rate,
        "enabled_metrics": ["levels", "pitch", "resonance", "resonance_scale"],
    }


class Gate:
    """The core's room-level gate (voicing_gate.rs), which the packet JSON does not carry."""

    def __init__(self) -> None:
        self._room: deque[float] = deque(maxlen=10 * PACKETS_PER_S)

    def observe(self, rms: float, voiced: bool) -> None:
        if (not voiced or not self._room) and rms > 1e-5:
            self._room.append(rms)

    def min_rms(self) -> float:
        floor = 10 ** (-50 / 20)
        if not self._room:
            return floor
        return float(max(floor, min(10 ** (-30 / 20), min(self._room) * 10 ** (10 / 20))))


class Rolling:
    """Practice's resonance number: the median over the last three seconds of voiced time."""

    def __init__(self) -> None:
        self._samples: deque[tuple[float, float]] = deque()

    def update(self, voiced_ms: float, value: float | None) -> float | None:
        if value is not None:
            self._samples.append((voiced_ms, value))
        while self._samples and self._samples[0][0] < voiced_ms - GAUGE_VOICED_MS:
            self._samples.popleft()
        if len(self._samples) < GAUGE_MIN_SAMPLES:
            return None
        return float(np.median([value for _, value in self._samples]))


@dataclass(frozen=True)
class Track:
    """One row per 20 ms packet. NaN is a missing number.

    Voicing is decided some packets after the sound it describes. ``source`` is the packet that
    holds that sound. ``level_db`` ignores a constant offset.
    """

    hop: int
    voiced: np.ndarray
    source: np.ndarray
    f0_hz: np.ndarray
    level_db: np.ndarray
    shown: dict[str, np.ndarray]


def _levels_db(samples: np.ndarray, hop: int) -> np.ndarray:
    blocks = samples[: len(samples) // hop * hop].reshape(-1, hop).astype(float)
    return np.asarray(20 * np.log10(np.maximum(blocks.std(axis=1), 1e-6)))


def replay(samples: np.ndarray, rate: int, peak_filter: core.PeakFilter | None = None) -> Track:
    """Run one stream. ``peak_filter`` replaces the narrow filter in the side path, for tests."""
    hop = rate // PACKETS_PER_S
    live = core.StreamingAnalyzer(json.dumps(live_config(rate)), clock=lambda: 0.0)
    decimator = core.StreamingDecimator(source_rate_hz=rate, target_rate_hz=ANALYSIS_RATE_HZ)
    narrow = core.StreamingResonanceAccumulator(
        sample_rate_hz=decimator.output_rate_hz, peak_filter=peak_filter or core.NARROW_PEAK_FILTER
    )
    rolling = {"gauge": Rolling(), "narrow": Rolling()}
    gate = Gate()
    rows: list[tuple[bool, int, float | None]] = []
    shown: dict[str, list[float | None]] = {name: [] for name in READINGS}
    run, voiced_s = 0, 0.0
    for start in range(0, len(samples) - hop + 1, hop):
        block = np.ascontiguousarray(samples[start : start + hop], dtype="<f4")
        meta = json.dumps({"timestamp_s": start / rate})
        try:
            (packet,) = json.loads(live.accept_pcm_json(block.tobytes(), meta))
        except ValueError:
            # The core gave up on this packet and showed nothing. The next one works again.
            run = 0
            for values in shown.values():
                values.append(None)
            rows.append((False, max(0, start // hop - 6), None))
            continue
        frame = packet["frame"]
        end = round(frame["timestamp_s"] * rate)
        heard = samples[max(0, end - hop) : end] if "warming_up" not in frame["reasons"] else block
        gate.observe(float(np.sqrt(np.mean(heard.astype(float) ** 2))), frame["voiced"])
        narrow.add_samples(decimator.process(block), min_rms=gate.min_rms())
        run = run + 1 if frame["voiced"] else 0
        voiced = run >= ONSET_PACKETS
        # Added up as Practice does, rounding included, so the same samples leave the window.
        voiced_s += frame["duration_s"] if voiced else 0.0
        raw = {
            "gauge": packet["resonance"]["formant_dispersion_hz"],
            "narrow": narrow.metrics().formant_dispersion_hz,
        }
        for name, display in rolling.items():
            shown[name].append(display.update(voiced_s * 1000, raw[name] if voiced else None))
        scale = packet["resonance_scale"]
        shown["scale"].append(None if scale["confidence"] == "low" else scale["scale"])
        clear = voiced and "pitch_ambiguous" not in frame["reasons"]
        source = int(frame["timestamp_s"] * PACKETS_PER_S)
        rows.append((voiced, source, frame["f0_hz"] if clear else None))

    def column(values: list[float | None]) -> np.ndarray:
        return np.array([np.nan if value is None else value for value in values], dtype=float)

    return Track(
        hop,
        np.array([row[0] for row in rows], dtype=bool),
        np.array([row[1] for row in rows], dtype=int),
        column([row[2] for row in rows]),
        _levels_db(samples, hop),
        {name: column(values) for name, values in shown.items()},
    )


@dataclass(frozen=True)
class Measured:
    """One reading's meters, and the reason it cannot be used, if any."""

    values: dict[str, float | None]
    voiced_s: float
    snr_db: float
    problem: str | None


def _treble_db(samples: np.ndarray, rate: int) -> float:
    """Energy above 2 kHz against energy below it, in decibels."""
    size = 1024
    frames = samples[: len(samples) // size * size].reshape(-1, size) * np.hanning(size)
    power = np.sum(np.abs(np.fft.rfft(frames)) ** 2, axis=0)
    hz = np.fft.rfftfreq(size, 1 / rate)
    high = power[(hz >= TREBLE_SPLIT_HZ) & (hz <= 8_000)].sum()
    low = power[(hz >= 80) & (hz < TREBLE_SPLIT_HZ)].sum()
    return float(10 * np.log10((high + 1e-20) / (low + 1e-20)))


def _steady(f0_hz: np.ndarray) -> bool:
    """Whether pitch stays within a fifth of its median, so no octave error can set it."""
    found = f0_hz[np.isfinite(f0_hz)]
    if len(found) < MIN_SHOWN_PACKETS:
        return False
    far = np.abs(12 * np.log2(found / np.median(found))) > FAR_PITCH_ST
    return bool(np.mean(far) <= MAX_FAR_PITCH)


def measure(reading: Reading, track: Track, samples: np.ndarray, rate: int, seed: int) -> Measured:
    """The settled numbers of one reading: its last three seconds of voiced packets."""
    first, last = reading.start // track.hop, min(reading.end // track.hop, len(track.voiced))
    voiced = first + np.flatnonzero(track.voiced[first:last])
    voiced_s = len(voiced) / PACKETS_PER_S
    lost = reading.end - len(samples) >= rate // PACKETS_PER_S
    if lost or voiced_s < MIN_VOICED_S:
        empty = dict.fromkeys((*READINGS, *FAKES))
        reason = "some sound is missing" if lost else "less than four seconds of voice"
        return Measured(empty, voiced_s, 0.0, reason)
    settled = voiced[-SETTLED_PACKETS:]

    def middle(column: np.ndarray) -> float | None:
        values = column[settled]
        values = values[np.isfinite(values)]
        return float(np.median(values)) if len(values) >= MIN_SHOWN_PACKETS else None

    def cut(packets: np.ndarray) -> np.ndarray:
        blocks = track.source[packets]
        return np.concatenate([samples[i * track.hop : (i + 1) * track.hop] for i in blocks])

    level = float(np.median(track.level_db[track.source[voiced]]))
    noise = float(np.percentile(track.level_db[max(0, first - PACKETS_PER_S) : last], 5))
    peaks = np.abs(cut(voiced))
    clipped = float(np.mean(peaks >= 0.99 * peaks.max()))
    digest = hashlib.sha256(f"{seed}/{reading.card.card}".encode()).digest()
    values: dict[str, float | None] = {name: middle(track.shown[name]) for name in READINGS}
    values |= {
        "treble": _treble_db(cut(settled), rate),
        "pitch": middle(track.f0_hz),
        "loudness": level,
        "random": int.from_bytes(digest[:4]) / 2**32,
    }
    problem = None
    if level - noise < MIN_SNR_DB:
        problem = "too noisy"
    elif clipped > MAX_CLIPPED:
        problem = "the microphone clipped"
    elif not _steady(track.f0_hz[voiced]):
        problem = "no steady pitch"
    return Measured(values, voiced_s, level - noise, problem)


def measure_session(session: Session) -> dict[str, Measured]:
    """Every kept reading, measured on its own continuous stream."""
    readings = session.readings()
    seed = session.plan["seed"]
    results: dict[str, Measured] = {}
    for stream, event in session.streams().items():
        wanted = [reading for reading in readings.values() if reading.stream == stream]
        if not wanted:
            continue
        samples, rate = session.audio(stream), int(event["sample_rate_hz"])
        track = replay(samples, rate)
        for reading in wanted:
            results[reading.card.card] = measure(reading, track, samples, rate, seed)
    return results


def pairs_of(
    session: Session, measured: dict[str, Measured], heard: dict[str, bool] | None = None
) -> tuple[list[Pair], dict[str, str]]:
    """Usable pairs, and the reason for each pair left out."""
    members: dict[str, dict[bool, str]] = {}
    kinds: dict[str, str] = {}
    for card in session.cards():
        # An unchanged pair has two plain cards; its flag only says which was planned second.
        members.setdefault(card.pair, {})[card.changed] = card.card
        kinds[card.pair] = card.kind
    pairs, dropped = [], {}
    for name, cards in members.items():
        if any(card not in measured for card in cards.values()):
            dropped[name] = "a reading is missing"
            continue
        plain, changed = measured[cards[False]], measured[cards[True]]
        problem = plain.problem or changed.problem
        if not problem and None in (plain.values["pitch"], changed.values["pitch"]):
            problem = "no steady pitch"
        short, long = sorted((plain.voiced_s, changed.voiced_s))
        if problem or short < MIN_PAIR_SHARE * long:
            dropped[name] = problem or "one reading is much shorter than the other"
            continue
        shifts: dict[str, float | None] = {}
        for meter in (*READINGS, *FAKES):
            a, b = plain.values[meter], changed.values[meter]
            if a is None or b is None:
                shifts[meter] = None
            else:
                shifts[meter] = log(b / a) if meter in LOG_METERS else b - a
        low, high = plain.values["pitch"], changed.values["pitch"]
        assert low is not None and high is not None
        pairs.append(
            Pair(name, kinds[name], shifts, 12 * log2(high / low), (heard or {}).get(name))
        )
    return pairs, dropped
