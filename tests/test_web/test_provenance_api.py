"""The installed server stamps each stored report with the input hash (ADR 0004).

``tests/fixtures/audio/cmu-slt-a0001.flac`` is a FLAC encoding of
``spikes/fixtures/cmu-slt-a0001.wav``, made with ffmpeg 9.0.2:

    ffmpeg -i spikes/fixtures/cmu-slt-a0001.wav -c:a flac -fflags +bitexact \
        -map_metadata -1 tests/fixtures/audio/cmu-slt-a0001.flac
"""

import hashlib
from contextlib import ExitStack
from io import BytesIO
from pathlib import Path

import pytest

from tests.helpers.web_api import _enter_analysis_patches
from vocal_analyzer.web import analysis_runtime

REPO = Path(__file__).resolve().parents[2]
WAV = REPO / "spikes/fixtures/cmu-slt-a0001.wav"
FLAC = REPO / "tests/fixtures/audio/cmu-slt-a0001.flac"


def _stored_provenance(job_id: str) -> dict:
    job = analysis_runtime._get_job_store().get(job_id)
    assert job is not None and job.status == "done", job
    return job.result["provenance"]


def _upload(client, path: Path, content_type: str, **data: str) -> str:
    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        response = client.post(
            "/api/v1/jobs",
            files={"file": (path.name, BytesIO(path.read_bytes()), content_type)},
            data=data or None,
        )
    assert response.status_code == 200, response.text
    return response.json()["job_id"]


@pytest.mark.parametrize(
    ("path", "content_type"), [(WAV, "audio/wav"), (FLAC, "audio/flac")], ids=["wav", "flac"]
)
def test_upload_records_the_hash_of_the_uploaded_bytes(client, path, content_type):
    expected = hashlib.sha256(path.read_bytes()).hexdigest()

    job_id = _upload(client, path, content_type)

    provenance = _stored_provenance(job_id)
    assert provenance["input_sha256"] == expected
    # The installed app decodes the uploaded file itself; nothing converted is stored.
    assert provenance["stored_sha256"] is None
    assert provenance["runtime"]["kind"] == "installed"
    assert set(provenance) == {
        "method_versions", "analysis_settings", "input_sha256",
        "stored_sha256", "runtime", "profile",
    }
    session = client.get(f"/api/v1/sessions/{job_id}").json()
    assert session["result"]["provenance"]["input_sha256"] == expected


def test_held_take_records_the_hash_when_it_is_analysed(client):
    expected = hashlib.sha256(WAV.read_bytes()).hexdigest()
    job_id = _upload(client, WAV, "audio/wav", mode="hold", record_id="provenance-take")

    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        response = client.post(f"/api/v1/jobs/{job_id}/analyze")
    assert response.status_code == 202, response.text

    assert _stored_provenance(job_id)["input_sha256"] == expected


def test_rerun_keeps_the_original_hash_and_names_the_original(client):
    expected = hashlib.sha256(FLAC.read_bytes()).hexdigest()
    original = _upload(client, FLAC, "audio/flac")

    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        response = client.post(f"/api/v1/sessions/{original}/jobs")
    assert response.status_code == 200, response.text
    rerun = response.json()["job_id"]

    provenance = _stored_provenance(rerun)
    assert provenance["input_sha256"] == expected
    assert provenance["rerun_of"] == original
