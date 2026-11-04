"""The person's edited transcript of a saved session through PUT /api/v1/sessions/{id}/transcript.

Sessions come from the mocked analysis in ``tests/helpers/web_api.py``, whose Whisper words
are "hello" (0.0-0.5 s) and "world" (0.6-1.0 s).
"""

from __future__ import annotations

from tests.helpers.web_api import _seed_job, _upload_with_analysis
from vocal_analyzer.storage.edited_transcripts import edited_transcript_path
from vocal_analyzer.web import analysis_runtime


def _put(client, session_id: str, words: object):
    return client.put(f"/api/v1/sessions/{session_id}/transcript", json={"words": words})


def _typed(*texts: str) -> list[dict]:
    return [{"text": text} for text in texts]


def _row(start: float, end: float, *texts: str) -> list[dict]:
    """Words typed into the row from ``start`` to ``end`` s, each carrying the row's span."""
    return [{"text": text, "start": start, "end": end} for text in texts]


def _seed_gap_session(job_id: str) -> None:
    """A session whose Whisper heard "so" (28-30 s) and "then" (48-49 s) around a gap."""
    segments = [
        {"text": "so", "start": 28.0, "end": 30.0},
        {"text": "then", "start": 48.0, "end": 49.0},
    ]
    _seed_job(job_id, status="done", result={"transcript": {"segments": segments}})


def test_a_session_without_edits_has_a_null_edited_transcript(client):
    session_id = _upload_with_analysis(client)

    assert client.get(f"/api/v1/sessions/{session_id}").json()["edited_transcript"] is None


def test_put_times_the_words_and_the_session_returns_them(client):
    session_id = _upload_with_analysis(client)

    response = _put(client, session_id, _typed("hello", "there", "friend"))

    assert response.status_code == 200, response.text
    stored = client.get(f"/api/v1/sessions/{session_id}").json()["edited_transcript"]
    assert stored == response.json()
    assert stored["schema"] == 1
    assert stored["consumed_by"] is None
    assert stored["whisper_words"] == [
        {"text": "hello", "start": 0.0, "end": 0.5},
        {"text": "world", "start": 0.6, "end": 1.0},
    ]
    # "world" (0.6-1.0 s) becomes "there friend": 5 of 11 characters, 0.6 + 0.4 * 5/11 = 0.782.
    assert stored["words"] == [
        {"text": "hello", "start": 0.0, "end": 0.5, "changed": False},
        {"text": "there", "start": 0.6, "end": 0.782, "changed": True},
        {"text": "friend", "start": 0.782, "end": 1.0, "changed": True},
    ]
    assert edited_transcript_path(analysis_runtime._get_job_store(), session_id).is_file()


def test_a_second_put_diffs_against_whispers_words_again(client):
    session_id = _upload_with_analysis(client)
    assert _put(client, session_id, _typed("goodbye", "world")).status_code == 200

    response = _put(client, session_id, _typed("hello", "world", "again"))

    assert response.json()["words"] == [
        {"text": "hello", "start": 0.0, "end": 0.5, "changed": False},
        {"text": "world", "start": 0.6, "end": 1.0, "changed": False},
        {"text": "again", "start": 1.0, "end": 1.0, "changed": True},
    ]


def test_put_keeps_whispers_probabilities_and_the_session_returns_them(client):
    segments = [
        {"text": "hello", "start": 0.0, "end": 0.5, "probability": 0.42},
        {"text": "world", "start": 0.6, "end": 1.0},
    ]
    _seed_job("sure-1", status="done", result={"transcript": {"segments": segments}})

    response = _put(client, "sure-1", _typed("hello", "word"))

    assert response.status_code == 200, response.text
    assert response.json()["whisper_words"] == [
        {"text": "hello", "start": 0.0, "end": 0.5, "probability": 0.42},
        {"text": "world", "start": 0.6, "end": 1.0},
    ]
    stored = client.get("/api/v1/sessions/sure-1").json()["edited_transcript"]
    assert stored == response.json()
    assert all("probability" not in word for word in stored["words"])


def test_put_for_an_unknown_session_is_404(client):
    assert _put(client, "no-such-session", _typed("hello")).status_code == 404


def test_put_with_a_malformed_body_is_422(client):
    session_id = _upload_with_analysis(client)

    assert _put(client, session_id, "hello world").status_code == 422
    assert _put(client, session_id, [1, 2]).status_code == 422
    assert _put(client, session_id, ["hello"]).status_code == 422
    assert client.put(
        f"/api/v1/sessions/{session_id}/transcript", json={"words": [], "extra": 1}
    ).status_code == 422
    assert client.get(f"/api/v1/sessions/{session_id}").json()["edited_transcript"] is None


def test_put_with_a_word_holding_spaces_is_422(client):
    session_id = _upload_with_analysis(client)

    response = _put(client, session_id, _typed("hello", "big world"))

    assert response.status_code == 422
    assert response.json()["code"] == "validation_failed"


def test_put_for_a_session_without_a_transcript_is_422(client):
    _seed_job("silent-1", status="done", result={"transcript": None})

    response = _put(client, "silent-1", _typed("hello"))

    assert response.status_code == 422
    assert "no transcript" in response.json()["message"]


def test_words_typed_into_a_no_words_row_share_its_span(client):
    _seed_gap_session("gap-1")

    response = _put(client, "gap-1", [*_typed("so"), *_row(30.0, 48.0, "hello", "there"),
                                      *_typed("then")])

    assert response.status_code == 200, response.text
    # "hello" and "there" have 5 characters each, so they halve 30-48 s.
    assert response.json()["words"] == [
        {"text": "so", "start": 28.0, "end": 30.0, "changed": False},
        {"text": "hello", "start": 30.0, "end": 39.0, "changed": True},
        {"text": "there", "start": 39.0, "end": 48.0, "changed": True},
        {"text": "then", "start": 48.0, "end": 49.0, "changed": False},
    ]


def test_a_span_over_a_kept_word_is_clamped_and_kept_words_ignore_spans(client):
    _seed_gap_session("gap-2")

    response = _put(client, "gap-2", [*_row(20.0, 40.0, "so", "hello", "there"),
                                      *_typed("then")])

    # "so" matches Whisper and keeps 28-30 s; the insertion is clamped from 20 s to 30 s.
    assert response.json()["words"] == [
        {"text": "so", "start": 28.0, "end": 30.0, "changed": False},
        {"text": "hello", "start": 30.0, "end": 35.0, "changed": True},
        {"text": "there", "start": 35.0, "end": 40.0, "changed": True},
        {"text": "then", "start": 48.0, "end": 49.0, "changed": False},
    ]


def test_a_recording_without_whisper_words_takes_words_placed_in_rows(client):
    _seed_job("silent-2", status="done", result={"transcript": None})

    response = _put(client, "silent-2", [*_row(10.0, 12.0, "hi", "there"),
                                         *_row(20.0, 25.0, "again")])

    assert response.status_code == 200, response.text
    assert response.json()["whisper_words"] == []
    # "hi" (2) and "there" (5) share 10-12 s: 10 + 2 * 2 / 7 = 10.571.
    assert response.json()["words"] == [
        {"text": "hi", "start": 10.0, "end": 10.571, "changed": True},
        {"text": "there", "start": 10.571, "end": 12.0, "changed": True},
        {"text": "again", "start": 20.0, "end": 25.0, "changed": True},
    ]
    unplaced = _put(client, "silent-2", [*_row(10.0, 12.0, "hi"), *_typed("there")])
    assert unplaced.status_code == 422
    assert "no transcript" in unplaced.json()["message"]


def test_a_malformed_span_is_422(client):
    _seed_gap_session("gap-3")

    for word in (
        {"text": "hello", "start": 30.0},
        {"text": "hello", "end": 48.0},
        {"text": "hello", "start": 48.0, "end": 30.0},
        {"text": "hello", "start": "soon", "end": 48.0},
    ):
        response = _put(client, "gap-3", [*_typed("so"), word, *_typed("then")])
        assert response.status_code == 422, word
    assert client.get("/api/v1/sessions/gap-3").json()["edited_transcript"] is None
