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


def test_a_session_without_edits_has_a_null_edited_transcript(client):
    session_id = _upload_with_analysis(client)

    assert client.get(f"/api/v1/sessions/{session_id}").json()["edited_transcript"] is None


def test_put_times_the_words_and_the_session_returns_them(client):
    session_id = _upload_with_analysis(client)

    response = _put(client, session_id, ["hello", "there", "friend"])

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
    assert _put(client, session_id, ["goodbye", "world"]).status_code == 200

    response = _put(client, session_id, ["hello", "world", "again"])

    assert response.json()["words"] == [
        {"text": "hello", "start": 0.0, "end": 0.5, "changed": False},
        {"text": "world", "start": 0.6, "end": 1.0, "changed": False},
        {"text": "again", "start": 1.0, "end": 1.0, "changed": True},
    ]


def test_put_for_an_unknown_session_is_404(client):
    assert _put(client, "no-such-session", ["hello"]).status_code == 404


def test_put_with_a_malformed_body_is_422(client):
    session_id = _upload_with_analysis(client)

    assert _put(client, session_id, "hello world").status_code == 422
    assert _put(client, session_id, [1, 2]).status_code == 422
    assert client.put(
        f"/api/v1/sessions/{session_id}/transcript", json={"words": [], "extra": 1}
    ).status_code == 422
    assert client.get(f"/api/v1/sessions/{session_id}").json()["edited_transcript"] is None


def test_put_with_a_word_holding_spaces_is_422(client):
    session_id = _upload_with_analysis(client)

    response = _put(client, session_id, ["hello", "big world"])

    assert response.status_code == 422
    assert response.json()["code"] == "validation_failed"


def test_put_for_a_session_without_a_transcript_is_422(client):
    _seed_job("silent-1", status="done", result={"transcript": None})

    response = _put(client, "silent-1", ["hello"])

    assert response.status_code == 422
    assert "no transcript" in response.json()["message"]
