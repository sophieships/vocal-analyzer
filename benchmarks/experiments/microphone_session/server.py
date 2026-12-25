"""The local page that runs a session and the later listening step.

``python -m benchmarks.experiments.microphone_session.server DIR`` serves this computer only.
The page sends sound in order with its position. The server appends a piece only at the end of
what it has, so a repeated request never doubles or loses sound.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import random
import re
import subprocess
import tempfile
import threading
import wave
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import numpy as np
import vocal_analyzer_core as core

from benchmarks.experiments.microphone_session.cards import CONTRAST, LEVEL_SENTENCE
from benchmarks.experiments.microphone_session.replay import PACKETS_PER_S, live_config
from benchmarks.experiments.microphone_session.store import Reading, Session

ROOT = Path(__file__).resolve().parents[3]
PAGE = Path(__file__).with_name("page")
STREAM = re.compile(r"block-[1-4]-[1-9][0-9]{0,2}")
EVENTS = frozenset(
    ("stream_start", "stream_end", "reading_start", "reading_end", "reading_void", "level")
)
MAX_BODY = 32 * 1024 * 1024
CLIP_RMS = 0.05
CLIP_PEAK = 0.95
SAMPLE_BYTES = 4
LIVE_KEYS = ("voiced", "f0_hz", "rms_dbfs", "gauge_hz", "scale", "scale_confidence")


class RefusedError(Exception):
    """A refused request, with its HTTP status."""

    def __init__(self, status: HTTPStatus, message: str) -> None:
        super().__init__(message)
        self.status = status


def _append(path: Path, data: bytes) -> None:
    with path.open("ab") as file:
        file.write(data)
        file.flush()
        os.fsync(file.fileno())


def _lines(path: Path) -> int:
    return path.read_bytes().count(b"\n") if path.exists() else 0


class InstalledLive:
    """The installed app's analyzer on one stream, one row per 20 ms packet."""

    def __init__(self, path: Path, rate: int) -> None:
        self._path, self._rate, self._hop = path, rate, rate // PACKETS_PER_S
        self._analyzer = core.StreamingAnalyzer(json.dumps(live_config(rate)), clock=lambda: 0.0)
        self._rest = np.zeros(0, dtype="<f4")
        self._packets = 0
        self._written = _lines(path)

    def feed(self, data: bytes) -> None:
        samples = np.concatenate([self._rest, np.frombuffer(data, dtype="<f4")])
        rows = []
        for start in range(0, len(samples) - self._hop + 1, self._hop):
            meta = json.dumps({"timestamp_s": self._packets * self._hop / self._rate})
            pcm = samples[start : start + self._hop].tobytes()
            self._packets += 1
            try:
                (packet,) = json.loads(self._analyzer.accept_pcm_json(pcm, meta))
            except ValueError:  # The core can refuse one packet and take the next.
                packet = None
            # After a restart the saved sound runs again, and rows already on disk stay.
            if self._packets > self._written:
                rows.append(self._row(packet))
        self._rest = samples[len(samples) // self._hop * self._hop :]
        _append(self._path, "".join(json.dumps(row) + "\n" for row in rows).encode())

    def _row(self, packet: dict[str, Any] | None) -> dict[str, Any]:
        if packet is None:
            return {"sample": self._packets * self._hop, **dict.fromkeys(LIVE_KEYS)}
        frame = packet["frame"]
        return {
            "sample": self._packets * self._hop,
            "voiced": frame["voiced"],
            "f0_hz": frame["f0_hz"],
            "rms_dbfs": frame["rms_dbfs"],
            "gauge_hz": packet["resonance"]["formant_dispersion_hz"],
            "scale": packet["resonance_scale"]["scale"],
            "scale_confidence": packet["resonance_scale"]["confidence"],
        }


class Desk:
    """Everything the two pages ask for, without HTTP."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self._lock = threading.Lock()
        self._live: dict[str, InstalledLive] = {}
        # The analyzer runs beside saving, so a slow computer never delays the sound.
        self._analysis = ThreadPoolExecutor(max_workers=1)

    def close(self) -> None:
        self._analysis.shutdown()

    def state(self) -> dict[str, Any]:
        with self._lock:
            kept = self.session.readings()
            cards = self.session.cards()
            following = next((card for card in cards if card.card not in kept), None)
            return {
                "level": LEVEL_SENTENCE,
                "live_config": live_config(0),
                "cards": [asdict(card) for card in cards],
                "kept": sorted(kept),
                "next": following and following.card,
                "block": following and following.block,
                "streams": list(self.session.streams()),
            }

    def event(self, event: dict[str, Any]) -> None:
        if event.get("type") not in EVENTS:
            raise RefusedError(HTTPStatus.BAD_REQUEST, "unknown event")
        stream = event.get("stream")
        if stream is not None and not STREAM.fullmatch(str(stream)):
            raise RefusedError(HTTPStatus.BAD_REQUEST, "unknown stream")
        event["time"] = datetime.now().astimezone().isoformat(timespec="milliseconds")
        with self._lock:
            path = self.session.folder / "events.jsonl"
            # A crash can cut the last line short. A new line keeps this event whole.
            if path.exists() and (data := path.read_bytes()) and not data.endswith(b"\n"):
                _append(path, b"\n")
            _append(path, (json.dumps(event) + "\n").encode())
            # Answers belong to the sound they were given for.
            if str(event["type"]).startswith("reading_"):
                (self.session.folder / "listening.json").unlink(missing_ok=True)

    def audio(self, stream: str, offset: int, data: bytes) -> int:
        """Append samples that start at ``offset`` and return the stored length."""
        with self._lock:
            started = self.session.streams().get(stream)
            if started is None:
                raise RefusedError(HTTPStatus.NOT_FOUND, "unknown stream")
            path = self.session.folder / "audio" / f"{stream}.f32"
            size = path.stat().st_size if path.exists() else 0
            if size % SAMPLE_BYTES:
                size -= size % SAMPLE_BYTES
                os.truncate(path, size)
            length = size // SAMPLE_BYTES
            if len(data) % SAMPLE_BYTES:
                raise RefusedError(HTTPStatus.BAD_REQUEST, "half a sample")
            if offset != length or not data:
                return length
            before = b"" if stream in self._live or not length else path.read_bytes()
            _append(path, data)
            if stream not in self._live:
                live = self.session.folder / "live" / f"{stream}-installed.jsonl"
                self._live[stream] = InstalledLive(live, int(started["sample_rate_hz"]))
            self._analysis.submit(self._live[stream].feed, before + data)
            return length + len(data) // SAMPLE_BYTES

    def browser_rows(self, stream: str, offset: int, data: bytes) -> int:
        """Append the browser version's rows by the same rule as sound."""
        with self._lock:
            if stream not in self.session.streams():
                raise RefusedError(HTTPStatus.NOT_FOUND, "unknown stream")
            path = self.session.folder / "live" / f"{stream}-browser.jsonl"
            length = _lines(path)
            if offset != length or not data:
                return length
            rows = json.loads(data)
            _append(path, "".join(json.dumps(row) + "\n" for row in rows).encode())
            return length + len(rows)

    def _trials(self) -> dict[str, tuple[str, tuple[str, str]]]:
        """Blind trials: an id with no meaning, its pair and its two cards in play order."""
        kept = self.session.readings()
        if len(kept) < len(self.session.cards()):
            return {}
        members: dict[str, list[str]] = {}
        for card in self.session.cards():
            members.setdefault(card.pair, []).append(card.card)
        rng = random.Random(self.session.plan["seed"] + 1)
        order = rng.sample(sorted(members), len(members))
        trials = {}
        for number, pair in enumerate(order, 1):
            first, second = rng.sample(members[pair], 2)
            trials[f"t{number:02d}"] = (pair, (first, second))
        return trials

    def _answers(self) -> dict[str, dict[str, Any]]:
        path = self.session.folder / "answers.jsonl"
        if not path.exists():
            return {}
        kept, trials, answers = self.session.readings(), self._trials(), {}
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue  # A crash can cut the last line short.
            if row["id"] in trials and row["sound"] == self._sound(trials[row["id"]][1], kept):
                answers[row["id"]] = row
        return answers

    @staticmethod
    def _sound(cards: tuple[str, str], kept: dict[str, Reading]) -> list[str]:
        """Which attempts a trial plays, so an answer lapses when one is read again."""
        return [f"{kept[card].stream}/{kept[card].start}" for card in cards]

    def trials(self) -> dict[str, Any]:
        with self._lock:
            times = [event["time"] for event in self.session.events() if "time" in event]
            today = datetime.now().astimezone().date().isoformat()
            return {
                "trials": list(self._trials()),
                "answered": sorted(self._answers()),
                "recorded_today": bool(times) and max(times)[:10] == today,
            }

    def clip(self, trial: str, place: int) -> bytes:
        """One clip as 16-bit WAV. Both clips of a trial have the same RMS level."""
        with self._lock:
            trials, kept = self._trials(), self.session.readings()
            if trial not in trials:
                raise RefusedError(HTTPStatus.NOT_FOUND, "unknown clip")
            streams = self.session.streams()
            readings = [kept[card] for card in trials[trial][1]]
            clips = [
                self.session.audio(reading.stream)[reading.start : reading.end].astype(float)
                for reading in readings
            ]
        levelled = [clip / (np.sqrt(np.mean(clip**2)) + 1e-12) for clip in clips]
        peak = max(float(np.abs(clip).max()) for clip in levelled)
        pcm = levelled[place] * min(CLIP_RMS, CLIP_PEAK / (peak + 1e-12)) * 32_767
        output = io.BytesIO()
        with wave.open(output, "wb") as file:
            file.setnchannels(1)
            file.setsampwidth(2)
            file.setframerate(int(streams[readings[place].stream]["sample_rate_hz"]))
            file.writeframes(pcm.astype("<i2").tobytes())
        return output.getvalue()

    def answer(self, answer: dict[str, Any]) -> None:
        """Keep one answer. The last one writes ``listening.json``."""
        with self._lock:
            trials = self._trials()
            trial, brighter = str(answer.get("id")), answer.get("brighter")
            changed = answer.get("changed")
            known = {"pitch", "weight", "breathiness", "nothing"}
            if (
                trial not in trials
                or brighter not in ("first", "second", "none")
                or not isinstance(changed, list)
                or not changed
                or not known.issuperset(changed)
            ):
                raise RefusedError(HTTPStatus.BAD_REQUEST, "incomplete answer")
            sound = self._sound(trials[trial][1], self.session.readings())
            row = {"id": trial, "brighter": brighter, "changed": changed, "sound": sound}
            _append(self.session.folder / "answers.jsonl", ("\n" + json.dumps(row) + "\n").encode())
            answers = self._answers()
            if not trials.keys() <= answers.keys():
                return
            cards = {card.card: card for card in self.session.cards()}
            heard, rows = {}, []
            for name, (pair, (first, second)) in trials.items():
                given = answers[name]
                kind = cards[first].kind
                picked = {"first": first, "second": second}.get(given["brighter"])
                if kind == CONTRAST:
                    heard[pair] = picked is not None and cards[picked].changed
                elif kind == "unchanged":
                    heard[pair] = picked is None and given["changed"] == ["nothing"]
                else:
                    heard[pair] = kind in given["changed"]
                rows.append({**given, "pair": pair, "picked": picked})
            path = self.session.folder / "listening.json"
            path.write_text(json.dumps({"heard": heard, "answers": rows}, indent=1), "utf-8")


def build_scripts() -> dict[str, bytes]:
    """Bundle the two pages and the app's own capture worklet."""
    entries = {
        "session.js": PAGE / "session.ts",
        "listen.js": PAGE / "listen.ts",
        "capture.js": ROOT / "web/app/mic-capture-worklet.ts",
    }
    with tempfile.TemporaryDirectory() as folder:
        for name, entry in entries.items():
            subprocess.run(
                [
                    ROOT / "node_modules/.bin/esbuild",
                    entry,
                    "--bundle",
                    "--format=esm",
                    "--log-level=warning",
                    f"--outfile={Path(folder) / name}",
                ],
                cwd=ROOT,
                check=True,
            )
        return {name: (Path(folder) / name).read_bytes() for name in entries}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: Server

    def log_message(self, format: str, *args: object) -> None:
        """Stay quiet: the page shows every problem."""

    def _reply(self, status: HTTPStatus, body: bytes, kind: str = "application/json") -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; "
            "style-src 'self' 'unsafe-inline'; frame-ancestors 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def _answer(self, post: bool) -> None:
        body = b""
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                self.close_connection = True
                raise RefusedError(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "too large")
            body = self.rfile.read(length)
            host, port = self.headers.get("Host", ""), self.server.server_address[1]
            # One name only: the lock against a second tab holds within one origin.
            if host != f"localhost:{port}":
                raise RefusedError(HTTPStatus.FORBIDDEN, "wrong host")
            origin = self.headers.get("Origin")
            if post and origin is not None and origin != f"http://{host}":
                raise RefusedError(HTTPStatus.FORBIDDEN, "wrong origin")
            url = urlsplit(self.path)
            if post:
                offset = int(parse_qs(url.query).get("offset", ["0"])[0])
                self._reply(HTTPStatus.OK, json.dumps(self._post(url.path, offset, body)).encode())
            else:
                self._reply(HTTPStatus.OK, *self._get(url.path))
        except RefusedError as refused:
            self._reply(refused.status, json.dumps({"error": str(refused)}).encode())
        except ValueError:
            self._reply(HTTPStatus.BAD_REQUEST, b'{"error": "malformed request"}')

    def do_GET(self) -> None:
        self._answer(post=False)

    def do_POST(self) -> None:
        self._answer(post=True)

    def _get(self, path: str) -> tuple[bytes, str]:
        desk, name = self.server.desk, path.removeprefix("/")
        if path in ("/", "/listen"):
            page = PAGE / ("listen.html" if path == "/listen" else "session.html")
            return page.read_bytes(), "text/html; charset=utf-8"
        if name in self.server.scripts:
            return self.server.scripts[name], "text/javascript"
        if path == "/core.wasm":
            wasm = ROOT / "web/vocal-core/vocal_core_wasm.wasm"
            return wasm.read_bytes(), "application/wasm"
        if path == "/api/state":
            return json.dumps(desk.state()).encode(), "application/json"
        if path == "/api/listen":
            return json.dumps(desk.trials()).encode(), "application/json"
        if clip := re.fullmatch(r"/api/clip/(t\d\d)/([12])\.wav", path):
            return desk.clip(clip[1], int(clip[2]) - 1), "audio/wav"
        raise RefusedError(HTTPStatus.NOT_FOUND, "not here")

    def _post(self, path: str, offset: int, body: bytes) -> dict[str, Any]:
        desk = self.server.desk
        if path == "/api/event":
            desk.event(json.loads(body))
            return {}
        if path == "/api/listen":
            desk.answer(json.loads(body))
            return {}
        _, kind, stream = path.rsplit("/", 2)
        if STREAM.fullmatch(stream) and kind == "audio":
            return {"length": desk.audio(stream, offset, body)}
        if STREAM.fullmatch(stream) and kind == "live":
            return {"length": desk.browser_rows(stream, offset, body)}
        raise RefusedError(HTTPStatus.NOT_FOUND, "not here")


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, session: Session, port: int, scripts: dict[str, bytes]) -> None:
        super().__init__(("127.0.0.1", port), Handler)
        self.desk = Desk(session)
        self.scripts = scripts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--seed", type=int, help="Card order for a new folder (default: random)")
    args = parser.parse_args()
    seed = int.from_bytes(os.urandom(4)) if args.seed is None else args.seed
    server = Server(Session.create(args.folder, seed), args.port, build_scripts())
    print(f"Open http://localhost:{server.server_address[1]} in Chrome. Ctrl+C stops it.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.desk.close()


if __name__ == "__main__":
    main()
