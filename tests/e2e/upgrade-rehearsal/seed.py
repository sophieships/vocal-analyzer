"""A year of use, made with a release's own server and command line (README.md)."""

from __future__ import annotations

import subprocess
import time
import uuid
from pathlib import Path
from typing import Any

from lab import Home, Server, cli, serving, voice

RECORDINGS = 110
PRACTICE_TAKES = 240
GOAL = "feminine_reference"
NOTES = (
    "morning, tired",
    "after a cold \N{EM DASH} husky",
    "caf\N{LATIN SMALL LETTER E WITH ACUTE} \N{MICROPHONE}",
    "week {n} phrase",
)


def year(version: str, program: Path, home: Home, recordings: int = RECORDINGS) -> None:
    """Fill ``home`` through ``version``'s public surfaces only, oldest day first."""
    home.days_ago(365)
    if version == "v0.1.0":
        for setting in (("whisper-model", "base"), ("goal-profile", GOAL)):
            _must(cli(program, home, "config", "set", *setting))
    _references(program, home)
    with serving(program, home) as server:
        if version != "v0.1.0":
            _ok(server.call("PUT", "/config", _config(version)))
        if version not in ("v0.1.0", "v0.2.0"):
            _ok(server.call("PATCH", "/preferences", PREFERENCES))
            _practice(server, home)
        for take in range(recordings):
            _record(version, server, home, take, recordings)
        home.days_ago(3)
        saved = _sessions(server)
        for session in saved[5:7]:  # Someone deletes two recordings they dislike.
            _ok(server.call("DELETE", f"/sessions/{session}"))
        rerun = "rerun" if version == "v0.1.0" else "jobs"
        for session in saved[10:12]:  # And analyzes two again with other settings.
            answer = _ok(
                server.call("POST", f"/sessions/{session}/{rerun}", {"pitch_floor": 90}, {})
            )
            path = "/status/" if version == "v0.1.0" else "/jobs/"
            _finished(server, path + answer.json()["job_id"])
        if version not in ("v0.1.0", "v0.2.0"):
            for session in saved[14:16]:  # And types the words of two others.
                words = [{"text": word, "start": 0.2, "end": 1.4} for word in ("author", "of")]
                _ok(server.call("PUT", f"/sessions/{session}/transcript", {"words": words}))
    clip = home.path / "from the command line.wav"
    for take in range(6):
        home.days_ago(350 - take * 60)
        clip.write_bytes(voice(5_000 + take * 11))
        _must(
            cli(
                program,
                home,
                "analyze",
                str(clip),
                "--label",
                f"terminal take {take}",
                "--format",
                "json",
            )
        )
    home.today()


def _config(version: str) -> dict[str, Any]:
    basic = {"whisper_model": "base", "goal_profile": GOAL}
    if version == "v0.2.0":
        return basic
    return {
        **basic,
        "whisper_backend": "faster-whisper",
        "show_classification": False,
        "pitch_floor": 85,
        "pitch_ceiling": 500,
        "sibilant_method": "off",
    }


PREFERENCES = {
    "target_overrides": {"pitch": {"low": 172.0, "high": 214.0, "anchor": 185.0}},
    "display": {"resonance_unit": "vtl_cm", "default_timeline_zoom": "phrase"},
    "surface_display": {
        "practice": {"feedback_mode": "glance", "chant_level": 3, "tour_seen": True}
    },
}


def _record(version: str, server: Server, home: Home, take: int, total: int) -> None:
    """Upload one take and wait for it: a clock that moves during an analysis looks like a
    stalled one, and v0.1.0 dates a recording when its analysis ends."""
    home.days_ago(364 - take * 360 / total)
    file = {"file": (f"take {take:03}.wav", voice(take))}
    fields: dict[str, Any] = {"goal_profile": GOAL}
    if version == "v0.1.0":
        job = _ok(server.call("POST", "/upload", fields, file)).json()["job_id"]
        _finished(server, f"/status/{job}")
        return
    if version != "v0.2.0":
        fields["label"] = NOTES[take % len(NOTES)].format(n=take // 2)
        if take % 3 == 0:
            fields["record_id"] = _take_id(take)
    _finished(server, "/jobs/" + _ok(server.call("POST", "/jobs", fields, file)).json()["job_id"])


def _take_id(take: int) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"practice take {take}"))


def _practice(server: Server, home: Home) -> None:
    for take in range(PRACTICE_TAKES):
        home.days_ago(364 - take * 1.5)
        body: dict[str, Any] = {
            "record_id": _take_id(take),
            "duration_seconds": 20 + take % 40,
            "exercise": "hum",
            "median_pitch_hz": 170 + take % 40,
            "self_rating": 1 + take % 5,
            "feedback_mode": ("guide", "glance", "blind")[take % 3],
        }
        if take % 4:  # Every fourth take tracks only, with no band to score against.
            body |= {"target_low": 172.0, "target_high": 214.0, "percent_in_target": take % 101}
            body |= {
                "median_dispersion_hz": 1040 + take % 90,
                "phrase_text": "The rainbow \N{RAINBOW}",
            }
            body |= {
                "error_unit": "cents",
                "median_offset": -12.5,
                "offset_iqr": 30,
                "scored_seconds": 9,
            }
        _ok(server.call("POST", "/practice-records", body))
    for take in (7, 8):
        _ok(server.call("DELETE", f"/practice-records/{_take_id(take)}"))


def _references(program: Path, home: Home) -> None:
    """Two enrolled voices, written by the release's own store: the model that makes a real
    vector is a separate download, so the numbers are made up and only their storage counts."""
    code = """
import hashlib, inspect
from vocal_analyzer.storage import enrollments
for index, name in enumerate(("my-goal-voice", "teacher")):
    known = inspect.signature(enrollments.save_enrollment).parameters
    fields = dict(name=name, embedding=tuple((i % 7 - 3 + index) / 40 for i in range(256)),
        embedding_model_name="wespeaker_voxceleb_resnet34", embedding_model_version="LM",
        artifact_sha256="a" * 64, preprocessing_id="fbank-v1",
        source_path=name + ".wav", source_sha256=hashlib.sha256(name.encode()).hexdigest())
    enrollments.save_enrollment(**{k: v for k, v in fields.items() if k in known})
"""
    _must(
        subprocess.run(
            [str(program.with_name("python")), "-c", code],
            env=home.environment(),
            cwd=home.path,
            capture_output=True,
            text=True,
            check=False,
        )
    )


def _sessions(server: Server) -> list[str]:
    body = _ok(server.call("GET", "/sessions?limit=200")).json()
    return [row["id"] for row in (body if isinstance(body, list) else body["items"])]


def _finished(server: Server, path: str) -> None:
    deadline = time.monotonic() + 300
    while time.monotonic() < deadline:
        status = _ok(server.call("GET", path)).json()
        if status["status"] == "done":
            return
        if status["status"] == "error":
            raise RuntimeError(f"{path}: {status}")
        time.sleep(0.03)
    raise RuntimeError(f"{path} did not finish")


def _ok(answer: Any) -> Any:
    if answer.status >= 300:
        raise RuntimeError(f"{answer.status}: {answer.body[:600]!r}")
    return answer


def _must(done: subprocess.CompletedProcess[str]) -> None:
    if done.returncode:
        raise RuntimeError(f"{done.args}: {done.stdout[-1500:]}{done.stderr[-1500:]}")
