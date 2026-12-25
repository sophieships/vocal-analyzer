"""Score simulated sessions, some built to give a wrong verdict, and count the mistakes.

``python -m benchmarks.experiments.microphone_session.simulate --sessions 12`` renders every
scenario as continuous sound and scores it like a recorded session.
"""

from __future__ import annotations

import argparse
import json
import tempfile
from collections import Counter, defaultdict
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np

from benchmarks.experiments.microphone_session.rules import FAKES, READINGS
from benchmarks.experiments.microphone_session.scorer import score
from benchmarks.experiments.microphone_session.store import Session
from benchmarks.experiments.microphone_session.voices import RATE, Delivery, Speaker, record

Change = Callable[[np.ndarray, int, np.random.Generator], np.ndarray]


def _automatic_gain(samples: np.ndarray, block: int, rng: np.random.Generator) -> np.ndarray:
    """A phone that pulls every half second toward one level, slowly up and quickly down."""
    size, gain, output = RATE // 50, 1.0, samples.copy()
    for start in range(0, len(samples) - size + 1, size):
        level = float(np.sqrt(np.mean(samples[start : start + size] ** 2)))
        if level > 3e-3:
            wanted = min(8.0, 0.1 / level)
            gain += (wanted - gain) * (0.3 if wanted < gain else 0.02)
        output[start : start + size] *= gain
    return output


def _hum(size: int, rng: np.random.Generator, level: float) -> np.ndarray:
    """Fan noise: low-pass filtered noise with a weak blade tone."""
    if not size:
        return np.zeros(0)
    spectrum = np.fft.rfft(rng.standard_normal(size))
    hz = np.fft.rfftfreq(size, 1 / RATE)
    noise = np.fft.irfft(spectrum / (1 + (hz / 300) ** 2) ** 0.5, size)
    noise = noise / np.sqrt(np.mean(noise**2)) + 0.3 * np.sin(
        2 * np.pi * 118 * np.arange(size) / RATE
    )
    return np.asarray(level * noise)


def _noisy_room(samples: np.ndarray, block: int, rng: np.random.Generator) -> np.ndarray:
    return samples + _hum(len(samples), rng, 0.012)


def _fan_from_halfway(samples: np.ndarray, block: int, rng: np.random.Generator) -> np.ndarray:
    start = {1: len(samples), 2: len(samples) // 2}.get(block, 0)
    output = samples.copy()
    output[start:] += _hum(len(samples) - start, rng, 0.008)
    return output


def _treble_tilt(samples: np.ndarray, block: int, rng: np.random.Generator) -> np.ndarray:
    """A microphone that turns a little each block and loses or gains treble."""
    spectrum = np.fft.rfft(samples)
    hz = np.fft.rfftfreq(len(samples), 1 / RATE)
    db = np.interp(np.log2(np.maximum(hz, 1) / 1000), [0, 3], [0, 3.0 * (block - 2)])
    return np.fft.irfft(spectrum * 10 ** (db / 20), len(samples))


SCENARIOS: dict[str, tuple[Callable[[Speaker], Speaker], Change | None]] = {
    "plain": (lambda s: s, None),
    "small change": (lambda s: replace(s, brightness=0.04), None),
    "no brightness change": (lambda s: replace(s, brightness=0.0), None),
    "only pitch moves": (
        lambda s: replace(s, brightness=0.0, spill_pitch_st=3.0),
        None,
    ),
    "only weight moves": (lambda s: replace(s, brightness=0.0), None),
    "pitch spills over": (lambda s: replace(s, spill_pitch_st=2.0), None),
    "loud voice": (lambda s: replace(s, base=replace(s.base, gain=9.0)), None),
    "automatic gain": (lambda s: s, _automatic_gain),
    "noisy room": (lambda s: s, _noisy_room),
    "fan from halfway": (lambda s: s, _fan_from_halfway),
    "turning microphone": (lambda s: s, _treble_tilt),
    "one card misread": (lambda s: s, None),
    "one take cut off": (lambda s: s, None),
    "uneven speaker": (lambda s: replace(s, wobble=2.5), None),
}


def _misread(session: Session, kind: str) -> None:
    """Swap the instructions of one pair of ``kind`` in the plan the speaker follows."""
    plan = session.plan
    pair = next(card["pair"] for card in plan["cards"] if card["kind"] == kind)
    for card in plan["cards"]:
        if card["pair"] == pair:
            card["changed"] = not card["changed"]
    (session.folder / "plan.json").write_text(json.dumps(plan), encoding="utf-8")


def _cut_off(session: Session) -> None:
    """End one brightness reading after two seconds."""
    card = next(card.card for card in session.cards() if card.kind == "brightness")
    path = session.folder / "events.jsonl"
    events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    start = next(e["sample"] for e in events if e["type"] == "reading_start" and e["card"] == card)
    for event in events:
        if event["type"] == "reading_end" and event["card"] == card:
            event["sample"] = start + 2 * RATE
    path.write_text("".join(json.dumps(event) + "\n" for event in events), encoding="utf-8")


def speaker(seed: int) -> Speaker:
    rng = np.random.default_rng([seed, 77])
    base = Delivery(
        f0_hz=float(rng.uniform(110, 230)),
        formants=float(rng.uniform(0.92, 1.12)),
        rd=float(rng.uniform(0.8, 1.3)),
    )
    return Speaker(seed, base, brightness=float(rng.uniform(0.06, 0.12)))


def simulate(scenario: str, seed: int) -> dict[str, str]:
    """Every meter's verdict on one simulated session."""
    adjust, change = SCENARIOS[scenario]
    with tempfile.TemporaryDirectory() as folder:
        session = Session.create(Path(folder), seed)
        voice = adjust(speaker(seed))
        if scenario == "only weight moves":
            _only_weight(session)
        record(session, voice)
        if change:
            rng = np.random.default_rng([seed, 5])
            for stream in session.streams():
                path = session.folder / "audio" / f"{stream}.f32"
                changed = change(
                    session.audio(stream).astype(float), int(stream.split("-")[1]), rng
                )
                path.write_bytes(np.clip(changed, -1, 1).astype("<f4").tobytes())
        if scenario == "only weight moves":
            _restore(session)
        if scenario == "one card misread":
            _misread(session, "brightness")
        if scenario == "one take cut off":
            _cut_off(session)
        result = score(session)
    row = {meter: result["verdicts"][meter]["verdict"] for meter in (*READINGS, *FAKES)}
    return {**row, "session": result["session_problem"] or "ok", "detail": json.dumps(result)}


def _only_weight(session: Session) -> None:
    """The speaker answers every brightness card with a weight change."""
    plan = session.plan
    for card in plan["cards"]:
        if card["kind"] == "brightness":
            card["kind"], card["title"] = "weight", "was brightness"
    (session.folder / "plan.json").write_text(json.dumps(plan), encoding="utf-8")


def _restore(session: Session) -> None:
    plan = session.plan
    for card in plan["cards"]:
        if card["title"] == "was brightness":
            card["kind"] = "brightness"
    (session.folder / "plan.json").write_text(json.dumps(plan), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sessions", type=int, default=12)
    parser.add_argument("--scenarios", nargs="*", default=list(SCENARIOS), choices=SCENARIOS)
    parser.add_argument("--first-seed", type=int, default=0)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--details", type=Path, help="Write every result as JSON lines")
    args = parser.parse_args()
    jobs = [
        (name, seed)
        for seed in range(args.first_seed, args.first_seed + args.sessions)
        for name in args.scenarios
    ]
    counts: dict[str, dict[str, Counter[str]]] = defaultdict(lambda: defaultdict(Counter))
    with ProcessPoolExecutor(args.workers) as pool:
        for (name, seed), row in zip(
            jobs, pool.map(simulate, *zip(*jobs, strict=True)), strict=True
        ):
            detail = row.pop("detail")
            for key, value in row.items():
                counts[name][key][value] += 1
            if args.details:
                with args.details.open("a", encoding="utf-8") as log:
                    log.write(
                        json.dumps({"scenario": name, "seed": seed})[:-1] + ", " + detail[1:] + "\n"
                    )
    for name, meters in counts.items():
        print(name)
        for meter, verdicts in meters.items():
            print(f"  {meter:<9}" + ", ".join(f"{v} {n}" for v, n in verdicts.most_common()))


if __name__ == "__main__":
    main()
