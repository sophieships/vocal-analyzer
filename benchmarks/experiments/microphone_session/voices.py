"""Synthetic speakers with known formants, reading whole sessions into the runner's format.

A voice is a glottal pulse train through five moving resonances. Brightness scales all five
together. Weight changes the pulse shape, breathiness adds aspiration, and neither moves a
formant. The passages become pseudo-words: vowels drawn per passage, joined by glides and
split by unvoiced gaps, so the two readings of a pair share their content.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cache

import numpy as np

from benchmarks.experiments.microphone_session.cards import Card
from benchmarks.experiments.microphone_session.store import Session
from benchmarks.tube.source import SourceSpec, render_source

RATE = 16_000
FRAME = 80
FFT = 1_024
# F1, F2 and F3 of a mid-sized voice; F4 and F5 stay near their usual places.
VOWELS_HZ = (
    (310, 2400, 3050),
    (420, 2150, 2800),
    (580, 1900, 2650),
    (730, 1650, 2550),
    (780, 1300, 2600),
    (600, 1050, 2600),
    (460, 950, 2550),
    (340, 1000, 2400),
    (510, 1500, 2550),
    (490, 1400, 1900),
)
BANDWIDTHS_HZ = (70.0, 100.0, 140.0, 220.0, 280.0)
GRID_HZ = 4.0


@dataclass(frozen=True)
class Delivery:
    """How one reading is spoken."""

    f0_hz: float = 170.0
    formants: float = 1.0
    rd: float = 1.0
    aspiration_db: float = -28.0
    gain: float = 1.0


@dataclass(frozen=True)
class Speaker:
    """One simulated speaker and how large each deliberate change is."""

    seed: int
    base: Delivery = field(default_factory=Delivery)
    brightness: float = 0.08
    pitch_st: float = 4.0
    heavy_rd: float = 0.6
    light_rd: float = 1.5
    breath_db: float = -8.0
    spill_pitch_st: float = 0.5
    spill_level_db: float = 1.0
    wobble: float = 1.0
    words_per_s: float = 2.6


def delivery(speaker: Speaker, card: Card, rng: np.random.Generator) -> Delivery:
    """The delivery of one card, with the small unplanned changes of a real reading."""
    base, half = speaker.base, 0.5 if card.changed else -0.5
    steps = {"formants": 0.0, "st": 0.0, "db": 0.0}
    rd, breath = base.rd, base.aspiration_db
    if card.kind == "brightness":
        steps = {
            "formants": half * speaker.brightness,
            "st": half * speaker.spill_pitch_st,
            "db": half * speaker.spill_level_db,
        }
    elif card.kind == "pitch":
        steps["st"] = half * speaker.pitch_st
    elif card.kind == "weight":
        rd = speaker.heavy_rd if card.changed else speaker.light_rd
        steps["db"] = 3.0 * half
    elif card.kind == "breathiness" and card.changed:
        rd, breath = 2.0, speaker.breath_db
    noise = rng.standard_normal(4) * speaker.wobble
    return Delivery(
        base.f0_hz * 2 ** ((steps["st"] + 0.4 * noise[0]) / 12),
        base.formants * np.exp(steps["formants"] + 0.01 * noise[1]),
        float(np.clip(rd * np.exp(0.06 * noise[2]), 0.35, 2.6)),
        breath,
        base.gain * 10 ** ((steps["db"] + 1.0 * noise[3]) / 20),
    )


def speak(text: str, how: Delivery, rng: np.random.Generator, words_per_s: float) -> np.ndarray:
    """Pseudo-speech with one or two vowels per word. The text alone fixes the vowels."""
    content = np.random.default_rng([ord(c) for c in text])
    times, shapes, gates = [0.0], [content.integers(len(VOWELS_HZ))], [1.0]
    clock = 0.0
    for word in text.split():
        for _ in range(1 + (len(word) > 5)):
            length = (0.5 + 0.12 * content.random()) / words_per_s
            shape = content.integers(len(VOWELS_HZ))
            times += [clock + 0.3 * length, clock + 0.8 * length]
            shapes += [shape, shape]
            gates += [1.0, 1.0]
            clock += length
        gap = (0.35 + 0.5 * word.endswith((".", ","))) / words_per_s
        times += [clock + 0.02, clock + gap - 0.02]
        shapes += [shapes[-1], shapes[-1]]
        gates += [0.0, 0.0]
        clock += gap
    count = int(clock * RATE) // FRAME
    at = np.arange(count) * FRAME / RATE
    targets = np.array([VOWELS_HZ[shape] for shape in shapes], dtype=float)
    formants = np.stack(
        [np.interp(at, times, targets[:, k]) for k in range(3)]
        + [np.full(count, 3600.0), np.full(count, 4500.0)],
        axis=1,
    )
    formants *= how.formants
    contour = 1.5 * np.sin(2 * np.pi * at / 2.7 + rng.random() * 6) - 2.0 * (at % 3.5) / 3.5
    pitch = how.f0_hz * 2 ** (contour / 12)
    spec = SourceSpec(how.rd, 0.6, 3.0, how.aspiration_db, int(rng.integers(2**31)))
    source = render_source(
        spec, lambda t: float(np.interp(t, at, pitch)), count * FRAME / RATE, RATE
    )
    gate = np.interp(np.arange(len(source)) / RATE, times, gates)
    return _filter(source * gate, formants) * how.gain * 0.8


@cache
def _resonances(bandwidth_hz: float) -> np.ndarray:
    """One two-pole resonance per grid frequency, each with unit gain at zero."""
    z = np.exp(-2j * np.pi * np.arange(FFT // 2 + 1) / FFT)
    hz = np.arange(0, RATE / 2, GRID_HZ)[:, None]
    pole = np.exp(-np.pi * bandwidth_hz / RATE + 2j * np.pi * hz / RATE)
    response = np.abs(1 - pole) ** 2 / ((1 - pole * z) * (1 - np.conj(pole) * z))
    return np.asarray(response, dtype=np.complex64)


def _filter(source: np.ndarray, formants: np.ndarray) -> np.ndarray:
    """Overlap-added frames through five all-pole resonances with unit gain at zero."""
    window = np.hanning(2 * FRAME + 1)[:-1]
    padded = np.concatenate([np.zeros(FRAME), source, np.zeros(2 * FRAME)])
    starts = np.arange(len(formants)) * FRAME
    frames = padded[starts[:, None] + np.arange(2 * FRAME)] * window
    response = np.ones((len(formants), FFT // 2 + 1), dtype=np.complex64)
    for k, bandwidth in enumerate(BANDWIDTHS_HZ):
        response *= _resonances(float(bandwidth))[np.round(formants[:, k] / GRID_HZ).astype(int)]
    spoken = np.fft.irfft(np.fft.rfft(frames, FFT) * response, FFT)
    output = np.zeros(len(padded) + FFT)
    for start, frame in zip(starts, spoken, strict=True):
        output[start : start + FFT] += frame
    return output[FRAME : FRAME + len(source)] / 4


def record(
    session: Session, speaker: Speaker, *, pause_s: float = 3.0, noise: float = 1e-3
) -> None:
    """Write a whole session as the runner does: one continuous stream per block."""
    rng = np.random.default_rng(speaker.seed)
    level = str(session.plan["level"])
    for block in range(1, 5):
        stream = f"block-{block}-1"
        parts = [np.zeros(2 * RATE), speak(level, speaker.base, rng, speaker.words_per_s)]
        session.append({"type": "stream_start", "stream": stream, "sample_rate_hz": RATE})
        for card in (card for card in session.cards() if card.block == block):
            parts.append(np.zeros(round(pause_s * RATE)))
            spoken = speak(card.passage, delivery(speaker, card, rng), rng, speaker.words_per_s)
            place = {"card": card.card, "stream": stream}
            start = sum(map(len, parts))
            session.append({"type": "reading_start", "sample": start, **place})
            parts += [spoken, np.zeros(RATE // 2)]
            session.append({"type": "reading_end", "sample": sum(map(len, parts)), **place})
        samples = np.concatenate(parts)
        samples += rng.normal(0, noise, len(samples))
        path = session.folder / "audio" / f"{stream}.f32"
        path.write_bytes(np.clip(samples, -1, 1).astype("<f4").tobytes())
