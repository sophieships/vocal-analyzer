"""An analysis publishes its steps in the order it runs them (#1394).

The worker loads audio, transcribes, then analyzes. Its progress events must name those
steps in that order, so the progress fraction never moves backwards. Sessions come from
the mocked analysis in ``tests/helpers/web_api.py``, whose Whisper words are "hello" and
"world"; the ``client`` fixture runs each worker inline.
"""

from __future__ import annotations

from contextlib import ExitStack
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.helpers.web_api import _enter_analysis_patches, _upload_with_analysis
from vocal_analyzer.web.analysis_runtime import job_event_bus
from vocal_analyzer.web.events import JobEvent


@pytest.fixture
def published(client, monkeypatch) -> list[tuple[str, str, dict[str, Any]]]:
    """Every ``(job_id, type, data)`` the runtime publishes on its event bus."""
    events: list[tuple[str, str, dict[str, Any]]] = []
    bus = job_event_bus()
    publish = bus.publish

    def record(job_id: str, event: JobEvent) -> None:
        events.append((job_id, event.type, dict(event.data)))
        publish(job_id, event)

    monkeypatch.setattr(bus, "publish", record)
    return events


def _collapsed(events: list[tuple[str, str, dict[str, Any]]], job_id: str, key: str) -> list:
    """The progress events' ``key`` values for one job, with consecutive repeats collapsed."""
    values: list = []
    for event_job, event_type, data in events:
        if event_job == job_id and event_type == "progress" and data[key] not in values[-1:]:
            values.append(data[key])
    return values


def _types_after_progress(events: list[tuple[str, str, dict[str, Any]]], job_id: str) -> list:
    types = [event_type for event_job, event_type, _ in events if event_job == job_id]
    return types[len(types) - types[::-1].index("progress") :]


def test_a_transcribing_analysis_reports_queued_transcribing_analyzing_then_done(
    client,
    published,
):
    job_id = _upload_with_analysis(client)

    assert _collapsed(published, job_id, "phase") == ["queued", "transcribing", "analyzing"]
    assert _collapsed(published, job_id, "fraction") == [0.0, 0.35, 0.7]
    assert _types_after_progress(published, job_id) == ["done"]


def test_a_rerun_with_edited_words_goes_from_queued_to_analyzing(
    client: TestClient,
    published,
):
    source = _upload_with_analysis(client)
    edit = client.put(
        f"/api/v1/sessions/{source}/transcript",
        json={"words": [{"text": "hello"}, {"text": "there"}]},
    )
    assert edit.status_code == 200, edit.text
    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        response = client.post(
            f"/api/v1/sessions/{source}/jobs", data={"transcript_source": "edited"}
        )
    assert response.status_code == 200, response.text
    rerun = response.json()["job_id"]

    assert _collapsed(published, rerun, "phase") == ["queued", "analyzing"]
    assert _collapsed(published, rerun, "fraction") == [0.0, 0.7]
    assert _types_after_progress(published, rerun) == ["done"]
