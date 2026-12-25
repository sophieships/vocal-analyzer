"""The microphone session's local server: sound, reloads and the blind listening step."""

import http.client
import json
import threading

import numpy as np
import pytest

from benchmarks.experiments.microphone_session.server import Desk, Server
from benchmarks.experiments.microphone_session.store import Session

RATE = 16_000


@pytest.fixture
def desk(tmp_path):
    desk = Desk(Session.create(tmp_path, seed=3))
    yield desk
    desk.close()


def _start(desk, stream="block-1-1"):
    desk.event({"type": "stream_start", "stream": stream, "block": 1, "sample_rate_hz": RATE})


def _read(desk, card, start, end, stream="block-1-1"):
    desk.event({"type": "reading_start", "card": card, "stream": stream, "sample": start})
    desk.event({"type": "reading_end", "card": card, "stream": stream, "sample": end})


def test_a_repeated_or_early_piece_neither_doubles_nor_loses_sound(desk):
    _start(desk)
    sound = np.arange(960, dtype="<f4") / 960
    assert desk.audio("block-1-1", 0, sound[:480].tobytes()) == 480
    assert desk.audio("block-1-1", 0, sound[:480].tobytes()) == 480
    assert desk.audio("block-1-1", 640, sound[640:].tobytes()) == 480
    assert desk.audio("block-1-1", 480, sound[480:].tobytes()) == 960
    np.testing.assert_array_equal(desk.session.audio("block-1-1"), sound)


def test_a_restarted_server_goes_on_where_the_files_end(tmp_path):
    sound = np.random.default_rng(0).normal(0, 0.01, RATE).astype("<f4")
    rows = {}
    for name, cuts in (("whole", [RATE]), ("restarted", [5_000, RATE])):
        session = Session.create(tmp_path / name, seed=3)
        start = 0
        for index, end in enumerate(cuts):
            desk = Desk(session)
            if not index:
                _start(desk)
            assert desk.audio("block-1-1", start, sound[start:end].tobytes()) == end
            desk.close()
            start = end
        rows[name] = (session.folder / "live/block-1-1-installed.jsonl").read_text()
    assert len(rows["whole"].splitlines()) == 50
    assert rows["restarted"] == rows["whole"]


def test_a_reload_keeps_finished_cards_and_drops_the_one_in_progress(desk):
    _start(desk)
    _read(desk, "r01", 0, 100)
    _read(desk, "r02", 100, 200)
    desk.event({"type": "reading_void", "card": "r02", "reason": "redo"})
    desk.event({"type": "reading_start", "card": "r02", "stream": "block-1-1", "sample": 200})
    state = desk.state()
    assert (state["kept"], state["next"], state["block"]) == (["r01"], "r02", 1)
    assert state["streams"] == ["block-1-1"]


def test_an_event_after_a_cut_line_survives(desk):
    _start(desk)
    with (desk.session.folder / "events.jsonl").open("a") as log:
        log.write('{"type": "reading_st')
    _read(desk, "r01", 0, 100)
    assert desk.state()["kept"] == ["r01"]


def test_the_listener_gets_no_hint_and_equal_loudness(desk):
    _start(desk)
    cards = desk.session.cards()
    sound = np.random.default_rng(0).normal(0, 1, 40 * 800) * np.repeat(
        np.linspace(0.001, 0.2, 40), 800
    )
    desk.audio("block-1-1", 0, sound.astype("<f4").tobytes())
    for index, card in enumerate(cards):
        _read(desk, card.card, index * 800, (index + 1) * 800)
    shown = desk.trials()
    assert set(shown) == {"trials", "answered", "recorded_today"}
    assert shown["trials"] == [f"t{number:02d}" for number in range(1, 21)]
    order = [pair for pair, _ in desk._trials().values()]
    assert order != sorted(order)
    levels = [np.std(np.frombuffer(desk.clip("t01", place)[44:], dtype="<i2")) for place in (0, 1)]
    assert levels[0] == pytest.approx(levels[1], rel=0.01)

    kinds = {card.pair: card.kind for card in cards}
    changed = {card.card: card.changed for card in cards}
    for trial, (pair, (first, _)) in desk._trials().items():
        assert not (desk.session.folder / "listening.json").exists()
        kind, brighter = kinds[pair], "none"
        if kind == "brightness":
            brighter = "first" if changed[first] else "second"
        named = kind if kind in ("pitch", "weight", "breathiness") else "nothing"
        desk.answer({"id": trial, "brighter": brighter, "changed": [named]})
    heard = json.loads((desk.session.folder / "listening.json").read_text())["heard"]
    assert heard == dict.fromkeys(kinds, True)


def test_other_hosts_and_origins_are_refused(tmp_path):
    server = Server(Session.create(tmp_path, seed=3), 0, {})
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]

    def status(method, path, **headers):
        headers.setdefault("Host", f"localhost:{port}")
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        connection.request(method, path, body=b"{}" if method == "POST" else None, headers=headers)
        return connection.getresponse().status

    try:
        assert status("GET", "/api/state") == 200
        assert status("GET", "/api/state", Host=f"127.0.0.1:{port}") == 403
        assert status("GET", "/api/state", Host="example.com") == 403
        event = "/api/event"
        assert status("POST", event, Origin="http://example.com") == 403
        assert status("POST", event, Origin=f"http://localhost:{port}") == 400
        assert status("GET", "/../store.py") == 404
    finally:
        server.shutdown()
        server.desk.close()


def test_listening_waits_for_every_card_and_answers_lapse_with_new_sound(desk):
    _start(desk)
    desk.audio("block-1-1", 0, np.ones(50 * 800, dtype="<f4").tobytes())
    names = [card.card for card in desk.session.cards()]
    for index, card in enumerate(names[:-1]):
        _read(desk, card, index * 800, (index + 1) * 800)
    assert desk.trials()["trials"] == []
    _read(desk, names[-1], 39 * 800, 40 * 800)
    trials = desk.trials()["trials"]
    for trial in trials:
        desk.answer({"id": trial, "brighter": "none", "changed": ["nothing"]})
    with (desk.session.folder / "answers.jsonl").open("a") as log:
        log.write('{"id": "t0')
    assert len(desk.trials()["answered"]) == 20
    assert (desk.session.folder / "listening.json").exists()
    _read(desk, names[-1], 40 * 800, 41 * 800)
    assert len(desk.trials()["answered"]) == 19
    assert not (desk.session.folder / "listening.json").exists()
