"""Golden-contract coverage for lightweight takes and speaker enrollments."""

from urllib.parse import quote
from uuid import uuid4

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tests.test_web.test_api import neural_tier_installed  # noqa: F401

from ._harness import (
    PinnedDefectError,
    _multipart_parts,
    body_is_invalid,
    cases,
    check_case,
    identifier_choices,
    operations,
    profile,
)

OWNS = [
    ("GET", "/api/v1/practice-records"),
    ("POST", "/api/v1/practice-records"),
    ("DELETE", "/api/v1/practice-records/{record_id}"),
    ("GET", "/api/v1/references"),
    ("POST", "/api/v1/references"),
    ("DELETE", "/api/v1/references/{name}"),
    ("GET", "/api/v1/speaker-references"),
]
OPS = {(op.method.upper(), op.path): op for op in operations()}
PRACTICE = "/api/v1/practice-records"
REFERENCES = "/api/v1/references"


def op(method, path):
    return OPS[method, path]


def overlong_upload_filename(case, response):
    if (
        case.operation.method != "post"
        or case.operation.path != REFERENCES
        or response.status_code != 500
        or response.json().get("code") != "audio_save_failed"
    ):
        return False
    return any(
        part.get_param("name", header="content-disposition") == "file"
        and part.get_filename() == "x" * 252 + ".wav"
        for part in _multipart_parts(
            response.request.content, response.request.headers["content-type"]
        )
    )


def practice_numeric_coercion(case, response):
    if response.status_code != 201 or not isinstance(case.body, dict):
        return False

    def normalized(sent, received):
        if isinstance(sent, dict) and isinstance(received, dict):
            return {key: normalized(value, received.get(key)) for key, value in sent.items()}
        if isinstance(sent, list) and isinstance(received, list):
            return [normalized(value, result) for value, result in zip(sent, received, strict=True)]
        if isinstance(sent, (str, bool)) and type(received) in (int, float):
            return received
        return sent

    corrected = case.derive()
    corrected.body = normalized(case.body, response.json())
    return body_is_invalid(case) and not body_is_invalid(corrected)


KNOWN = [("accepts-invalid", practice_numeric_coercion)]


@pytest.fixture(autouse=True)
def lane_storage(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path", lambda: tmp_path / "practice.db"
    )
    monkeypatch.setattr(
        "vocal_analyzer.storage.enrollments.enrollment_dir", lambda: tmp_path / "enrollments"
    )
    monkeypatch.setattr("vocal_analyzer.enrollment.neural.is_available", lambda: False)


@pytest.mark.parametrize("path", [PRACTICE, REFERENCES, "/api/v1/speaker-references"])
@profile
@given(data=st.data())
def test_list_inside_schema(client, path, data):
    check_case(data.draw(cases(op("GET", path))), client)


@profile
@given(data=st.data())
def test_practice_create_inside_schema(client, data):
    check_case(data.draw(cases(op("POST", PRACTICE))), client, known=KNOWN)


@profile
@given(data=st.data())
def test_practice_create_outside_schema(client, data):
    check_case(
        data.draw(cases(op("POST", PRACTICE), invalid_body=True)),
        client,
        known=KNOWN,
    )


@pytest.mark.parametrize("invalid", [False, True])
@profile
@given(data=st.data())
def test_reference_create_generated(client, data, invalid):
    check_case(
        data.draw(cases(op("POST", REFERENCES), invalid_body=invalid)),
        client,
        file_names={"file": "voice.wav"},
    )


def practice_case(body):
    return op("POST", PRACTICE).Case(body=body, media_type="application/json")


def reference_case(name="baseline", **extra):
    return op("POST", REFERENCES).Case(
        body={"name": name, "file": b"RIFF....WAVE", **extra},
        media_type="multipart/form-data",
    )


def create_take(client):
    body = {"record_id": str(uuid4()), "duration_seconds": 1.5}
    response = check_case(practice_case(body), client)
    assert response.status_code == 201
    return body


@pytest.fixture
def enrolled(client, monkeypatch, request):
    request.getfixturevalue("neural_tier_installed")
    from vocal_analyzer.storage.enrollments import list_enrollments

    monkeypatch.setattr("vocal_analyzer.web.references_api.list_enrollments", list_enrollments)
    monkeypatch.setattr("vocal_analyzer.engine.audio.load_audio", lambda _path: object())
    monkeypatch.setattr(
        "vocal_analyzer.engine.neural.speaker_embedding.compute_speaker_embedding",
        lambda _sound, _manifest, _path: ((0.6, 0.8), "wespeaker_voxceleb_resnet34", "LM"),
    )
    case = reference_case()
    response = check_case(case, client, file_names={"file": "voice.wav"})
    assert response.status_code == 201
    return "baseline"


@pytest.mark.parametrize("missing", [False, True])
@profile
@given(data=st.data())
def test_practice_delete_generated(client, missing, data):
    body = create_take(client)
    case = data.draw(
        cases(
            op("DELETE", PRACTICE + "/{record_id}"),
            identifier_choices(record_id=body["record_id"]),
            missing=missing,
        )
    )
    check_case(case, client)


@pytest.mark.parametrize("missing", [False, True])
@profile
@given(data=st.data())
def test_reference_delete_generated(client, enrolled, missing, data):
    # Re-enroll between examples after the previous example deletes it.
    from vocal_analyzer.storage.enrollments import save_enrollment

    save_enrollment(
        name=enrolled,
        embedding=(0.6, 0.8),
        embedding_model_name="wespeaker",
        embedding_model_version="v1",
        source_path="voice.wav",
        source_sha256="abc",
        artifact_sha256="abc",
        preprocessing_id="preprocessing",
    )
    case = data.draw(
        cases(
            op("DELETE", REFERENCES + "/{name}"), identifier_choices(name=enrolled), missing=missing
        )
    )
    check_case(case, client)


@pytest.mark.parametrize("name", [".", "..", "bad\\name", "a\x00b", "x" * 65, "x" * 1000])
def test_reference_filename_boundaries(client, name):
    check_case(reference_case(name), client)
    check_case(
        op("DELETE", REFERENCES + "/{name}").Case(
            path_parameters={
                "name": "%2E" * len(name) if name in {".", ".."} else quote(name, safe="")
            }
        ),
        client,
    )


@pytest.mark.parametrize("record_id", ["malformed", "a\x00b", "x" * 1000, "bad\\name"])
def test_practice_identifier_boundaries(client, record_id):
    check_case(practice_case({"record_id": record_id, "duration_seconds": 1}), client)
    check_case(
        op("DELETE", PRACTICE + "/{record_id}").Case(
            path_parameters={"record_id": quote(record_id, safe="")}
        ),
        client,
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("duration_seconds", -1),
        ("self_rating", 6),
        ("feedback_mode", "x" * 33),
        ("exercise_id", "x" * 65),
        ("phrase_text", "x" * 501),
        ("chain_step", 6),
    ],
)
def test_practice_body_boundaries(client, field, value):
    check_case(
        practice_case({"record_id": str(uuid4()), "duration_seconds": 1, field: value}), client
    )


@pytest.mark.parametrize("body", [{}, {"name": "baseline"}, {"file": b"audio"}])
def test_reference_missing_required_parts(client, body):
    check_case(op("POST", REFERENCES).Case(body=body, media_type="multipart/form-data"), client)


@pytest.mark.parametrize(
    "field,value",
    [
        ("duration_seconds", "1"),
        ("duration_seconds", True),
        ("self_rating", "3"),
        ("self_rating", True),
        ("scored_seconds", "2"),
    ],
)
@pytest.mark.xfail(
    strict=True,
    raises=PinnedDefectError,
    reason="contract-conformance accepts-invalid: practice numeric coercion; #1208",
)
def test_pin_practice_scalar_types(client, field, value):
    check_case(
        practice_case({"record_id": str(uuid4()), "duration_seconds": 1, field: value}),
        client,
        pin=[("accepts-invalid", practice_numeric_coercion)],
    )


def test_seeded_lists(client, enrolled):
    create_take(client)
    for path in [PRACTICE, REFERENCES, "/api/v1/speaker-references"]:
        response = check_case(op("GET", path).Case(), client)
        assert response.json()["items" if path == PRACTICE else "references"]


@pytest.mark.parametrize("filename", ["bad\x00.wav", "x" * 251 + ".wav"])
def test_reference_upload_filename_boundaries(client, filename):
    check_case(reference_case(), client, file_names={"file": filename})


@pytest.mark.parametrize(
    "body", [{}, {"duration_seconds": 1}, {"record_id": "0a9100d0-0000-4000-8000-000000000006"}]
)
def test_practice_required_fields(client, body):
    check_case(practice_case(body), client)


@pytest.mark.xfail(
    strict=True,
    raises=PinnedDefectError,
    reason="contract-conformance server-error: 256-byte upload filename returns500; #1209",
)
def test_pin_reference_overlong_upload_filename(client):
    check_case(
        reference_case(),
        client,
        file_names={"file": "x" * 252 + ".wav"},
        pin=[("server-error", overlong_upload_filename)],
    )
