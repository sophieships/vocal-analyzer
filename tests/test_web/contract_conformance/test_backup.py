"""Backup contract requests use archives exported from the installed fixture."""

import pytest
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st
from schemathesis.generation import GenerationMode
from schemathesis.generation.meta import ParameterLocation

from tests.test_web.installed_backup_fixture import isolate, seed
from vocal_analyzer.web.app import create_app

from ._harness import cases, check_case, operations, profile

OWNS = [
    ("GET", "/api/v1/backup"),
    ("POST", "/api/v1/backup/restore"),
    ("POST", "/api/v1/backup/restore/undo"),
]
OPS = {op.path: op for op in operations() if (op.method.upper(), op.path) in OWNS}
EXPORT = OPS["/api/v1/backup"]
RESTORE = OPS["/api/v1/backup/restore"]
UNDO = OPS["/api/v1/backup/restore/undo"]


@pytest.fixture
def installed(tmp_path, monkeypatch):
    installed = isolate(monkeypatch, tmp_path / "backup-contract")
    seed(installed)
    return installed


@pytest.fixture
def client(installed):
    with TestClient(create_app(job_store=installed.store)) as test_client:
        yield test_client


def archive(client):
    response = check_case(EXPORT.Case(), client)
    assert response.status_code == 200
    assert response.content.startswith(b"VABAK001")
    return response.content


def restore_case(payload, **kwargs):
    return RESTORE.Case(body={"file": payload}, media_type="multipart/form-data", **kwargs)


@profile
@given(data=st.data())
def test_restore_inside_schema(client, installed, data):
    case = data.draw(cases(RESTORE))
    case.body = {"file": archive(client)}
    response = check_case(case, client)
    assert response.status_code in {200, 409}


@profile
@given(data=st.data())
def test_restore_outside_body_schema(client, installed, data):
    check_case(data.draw(cases(RESTORE, invalid_body=True)), client)


@profile
@given(data=st.data())
def test_restore_outside_query_schema(client, installed, data):
    case = data.draw(
        cases(RESTORE, generation_mode=GenerationMode.NEGATIVE).filter(
            lambda case: case.meta.is_negative_at(ParameterLocation.QUERY)
        )
    )
    case.body = {"file": archive(client)}
    check_case(case, client)


@pytest.mark.parametrize("body", [{}, {"wrong_part": "archive"}])
def test_restore_missing_required_file(client, installed, body):
    response = check_case(RESTORE.Case(body=body, media_type="multipart/form-data"), client)
    assert response.status_code == 422


@pytest.mark.parametrize("payload", [b"not an archive", b"VABAK001\x00"])
def test_restore_invalid_archive(client, installed, payload):
    response = check_case(restore_case(payload), client)
    assert response.status_code == 422


@pytest.mark.parametrize(
    "parameter,value",
    [
        ("dry_run", "not-a-boolean"),
        ("duplicates", "\x00"),
    ],
)
def test_restore_query_boundaries(client, installed, parameter, value):
    response = check_case(restore_case(archive(client), query={parameter: value}), client)
    assert response.status_code == 422


# Export and undo declare no request inputs or identifiers to generate outside the schema.


def test_restore_into_empty_installation_and_undo(client, installed, monkeypatch, tmp_path):
    payload = archive(client)
    target = isolate(monkeypatch, tmp_path / "empty-installation")
    with TestClient(create_app(job_store=target.store)) as client:
        response = check_case(restore_case(payload), client)
        assert response.status_code == 200
        assert response.json()["added"] == {
            "sessions": 1,
            "unfinished_analyses": 1,
            "practice_records": 1,
            "speaker_references": 1,
        }
        assert target.store.get("session1").label == "Morning"
        undone = check_case(UNDO.Case(), client)
    assert undone.status_code == 200
    assert undone.json()["removed"] == {
        "recordings": 2,
        "practice_records": 1,
        "speaker_references": 1,
    }
    assert target.store.get("session1") is None
