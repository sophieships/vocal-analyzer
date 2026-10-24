from __future__ import annotations

import json
import lzma
from pathlib import Path

from scripts.redact_sidecars import redact_data_dir


def _write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload))


def test_only_listed_string_paths_are_kept_and_every_other_string_is_blanked(
    tmp_path: Path,
) -> None:
    data = tmp_path / "data"
    _write(
        data / "jobs" / "j1" / "job.json",
        {
            "id": "j1",
            "label": "Morning reading",
            "filename": "take 3.wav",
            "audio_path": "/Users/me/sessions/j1/audio.wav",
            "message": "Could not decode take 3.wav",
            "error": None,
            "input": {"formant_mode": "both", "speaker_reference_name": "Mum"},
        },
    )
    _write(
        data / "jobs" / "j1" / "result.json",
        {
            "schema_version": "2",
            "analysis": {"audio_info": {"file_path": "/tmp/up.wav", "sample_rate": 16000}},
            "transcript": {
                "full_text": "It was a bright cold day",
                "segments": [{"text": "It was", "start": 0.0, "end": 0.5}],
                "backend_name": "mlx",
            },
            "alignment": {"word_segments": [{"word_text": "bright", "start": 0.6}]},
            "metrics": [{"label": "F0", "value": 187.5, "unit": "Hz"}],
            "flags": [True, None],
        },
    )
    _write(data / "jobs" / "j2" / "job.json", {"id": "j2", "label": None})

    groups = redact_data_dir(data, tmp_path / "out")

    assert dict(groups) == {"keys-6": 1, "json-only": 1}
    assert json.loads((tmp_path / "out" / "keys-6" / "j1" / "job.json").read_text()) == {
        "id": "j1",
        "label": "xxxxxxxxxxxxxxx",
        "filename": "xxxxxxxxxx",
        "audio_path": "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx",
        "message": "xxxxxxxxxxxxxxxxxxxxxxxxxxx",
        "error": None,
        "input": {"formant_mode": "both", "speaker_reference_name": "xxx"},
    }
    result = json.loads(
        lzma.decompress((tmp_path / "out" / "keys-6" / "j1" / "result.json.xz").read_bytes())
    )
    assert result == {
        "schema_version": "2",
        "analysis": {"audio_info": {"file_path": "xxxxxxxxxxx", "sample_rate": 16000}},
        "transcript": {
            "full_text": "xxxxxxxxxxxxxxxxxxxxxxxx",
            "segments": [{"text": "xxxxxx", "start": 0.0, "end": 0.5}],
            "backend_name": "mlx",
        },
        "alignment": {"word_segments": [{"word_text": "xxxxxx", "start": 0.6}]},
        "metrics": [{"label": "F0", "value": 187.5, "unit": "Hz"}],
        "flags": [True, None],
    }
    assert json.loads((tmp_path / "out" / "json-only" / "j2" / "job.json").read_text()) == {
        "id": "j2",
        "label": None,
    }
    assert not (tmp_path / "out" / "json-only" / "j2" / "result.json.xz").exists()


def test_a_second_run_writes_the_same_bytes(tmp_path: Path) -> None:
    data = tmp_path / "data"
    _write(
        data / "jobs" / "j1" / "job.json",
        {"id": "j1", "label": "Evening", "created_at": "2026-05-01T09:00:00+00:00"},
    )
    _write(data / "jobs" / "j1" / "result.json", {"transcript": {"full_text": "Hello there"}})
    redact_data_dir(data, tmp_path / "first")

    redact_data_dir(data, tmp_path / "second")

    for name in ("job.json", "result.json.xz"):
        first = (tmp_path / "first" / "keys-1" / "j1" / name).read_bytes()
        assert (tmp_path / "second" / "keys-1" / "j1" / name).read_bytes() == first


def test_dates_move_together_so_the_earliest_is_2020_01_01(tmp_path: Path) -> None:
    data = tmp_path / "data"
    _write(
        data / "jobs" / "a" / "job.json",
        {
            "id": "a",
            "created_at": "2026-04-01T10:30:00.250000+00:00",
            "updated_at": "2026-04-03T12:00:00Z",
        },
    )
    _write(
        data / "jobs" / "a" / "result.json",
        {
            "analysis": {
                "timestamp": "2026-04-01T10:31:00+00:00",
                "audio_info": {"recording_date": "2026-04-01T10:29:00"},
            },
            "summary": "Recorded 2026-04-01T10:30:00.25 in the morning, reviewed 2026-04-02.",
        },
    )
    _write(data / "jobs" / "b" / "job.json", {"id": "b", "created_at": "2026-10-24T08:00:00+02:00"})

    redact_data_dir(data, tmp_path / "out")

    job_a = json.loads((tmp_path / "out" / "keys-2" / "a" / "job.json").read_text())
    assert (job_a["created_at"], job_a["updated_at"]) == (
        "2020-01-01T00:01:00.250000+00:00",
        "2020-01-03T01:31:00Z",
    )
    result = json.loads(
        lzma.decompress((tmp_path / "out" / "keys-2" / "a" / "result.json.xz").read_bytes())
    )
    assert result == {
        "analysis": {
            "timestamp": "2020-01-01T00:02:00+00:00",
            "audio_info": {"recording_date": "2020-01-01T00:00:00"},
        },
        "summary": "Recorded 2020-01-01T00:01:00.25 in the morning, reviewed 2020-01-01.",
    }
    job_b = json.loads((tmp_path / "out" / "json-only" / "b" / "job.json").read_text())
    assert job_b["created_at"] == "2020-07-24T21:31:00+02:00"
