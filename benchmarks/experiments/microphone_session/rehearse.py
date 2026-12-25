"""Rehearse a session in Chromium with synthetic voices, muted, from Start to verdict.

``python -m benchmarks.experiments.microphone_session.rehearse DIR --cards 4`` runs two passes.
The first plays one block's opening through Chromium's fake microphone file. The second speaks
each card when it appears, with a cough, a wrong card and a reload on the way. The level
sentence is a public CMU ARCTIC clip.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import threading
import wave
from dataclasses import replace
from pathlib import Path

import numpy as np

from benchmarks.experiments.microphone_session.scorer import report, score
from benchmarks.experiments.microphone_session.server import ROOT, Server, build_scripts
from benchmarks.experiments.microphone_session.store import Session
from benchmarks.experiments.microphone_session.voices import (
    RATE,
    Delivery,
    Speaker,
    delivery,
    speak,
)

LEVEL_CLIP = ROOT / "spikes/fixtures/cmu-slt-a0001.wav"
# The page's own timing (page/session.ts): two quiet seconds, and two before each card.
QUIET_S = 2.0
PREVIEW_S = 2.0
START_S = 0.6
TAIL_S = 1.2


def write_wav(path: Path, samples: np.ndarray) -> None:
    with wave.open(str(path), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(RATE)
        file.writeframes((np.clip(samples, -1, 1) * 32_767).astype("<i2").tobytes())


def read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path)) as file:
        return np.frombuffer(file.readframes(file.getnframes()), dtype="<i2") / 32_768


def spoken_cards(session: Session, speaker: Speaker, folder: Path, count: int) -> list[np.ndarray]:
    """One WAV per card, plus the level sentence."""
    rng = np.random.default_rng(speaker.seed)
    folder.mkdir(parents=True, exist_ok=True)
    write_wav(folder / "level.wav", read_wav(LEVEL_CLIP))
    clips = []
    for card in session.cards()[:count]:
        clip = speak(card.passage, delivery(speaker, card, rng), rng, speaker.words_per_s)
        write_wav(folder / f"{card.card}.wav", clip)
        clips.append(clip)
    return clips


def file_block(clips: list[np.ndarray], folder: Path) -> None:
    """One WAV for the fake microphone and the times to press Done, from its first sample."""
    clock, pieces, cues = 0.0, [], []
    for clip, before in zip(
        [read_wav(LEVEL_CLIP), *clips], [QUIET_S, *[PREVIEW_S] * len(clips)], strict=True
    ):
        silence = before + START_S
        pieces += [np.zeros(round(silence * RATE)), clip, np.zeros(round(TAIL_S * RATE))]
        clock += silence + len(clip) / RATE + TAIL_S
        cues.append(clock)
    sound = np.concatenate([*pieces, np.zeros(RATE * 5)])
    noise = np.random.default_rng(0).normal(0, 3e-4, len(sound))
    write_wav(folder / "block.wav", sound + noise)
    (folder / "cues.json").write_text(json.dumps(cues), encoding="utf-8")


def drive(session: Session, scripts: dict[str, bytes], *arguments: str) -> None:
    server = Server(session, 0, scripts)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://localhost:{server.server_address[1]}"
    script = Path(__file__).with_name("rehearse.mjs")
    try:
        subprocess.run(["node", script, "--url", url, *arguments], cwd=ROOT, check=True)
    finally:
        server.shutdown()
        server.desk.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--cards", type=int, default=40)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--brightness", type=float, default=0.08)
    parser.add_argument("--shots", type=Path, help="Folder for screenshots of one card")
    args = parser.parse_args()
    base = replace(Delivery(), gain=10.0)
    speaker = Speaker(args.seed, base, brightness=args.brightness)
    sound = args.folder / "sound"
    session = Session.create(args.folder / "session", args.seed)
    through_file = Session.create(args.folder / "fake-device", args.seed)
    clips = spoken_cards(session, speaker, sound, args.cards)
    file_block(clips[:2], sound)
    scripts = build_scripts()
    drive(through_file, scripts, "--sound", str(sound), "--cards", "2", "--device", "file")
    shots = ["--shots", str(args.shots)] if args.shots else []
    drive(session, scripts, "--sound", str(sound), "--cards", str(args.cards), *shots)
    print(report(score(session)))


if __name__ == "__main__":
    main()
