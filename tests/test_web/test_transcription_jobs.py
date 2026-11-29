"""Analysis jobs that transcribe at the same time share one MLX Whisper backend."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from threading import Barrier, Event, Lock
from types import SimpleNamespace
from unittest.mock import patch

from tests.helpers.web_api import _enter_analysis_patches, _session_items, _upload
from tests.test_web.conftest import analysis_client


def test_concurrent_mlx_jobs_take_turns_in_the_backend_and_finish(analysis_store):
    ready = Barrier(2)
    both_inside = Event()
    counting = Lock()
    active = peak = 0

    def resolve_backend(backend):
        ready.wait(timeout=5)
        return "mlx"

    def transcribe(audio, **kwargs):
        nonlocal active, peak
        with counting:
            active += 1
            peak = max(peak, active)
            if active == 2:
                both_inside.set()
        # Without serialization the other job's transcription enters while this one waits.
        both_inside.wait(timeout=0.5)
        with counting:
            active -= 1
        return {
            "text": " hello ",
            "segments": [
                {
                    "words": [
                        {"word": " hello", "start": 0.123456, "end": 0.56789},
                    ]
                }
            ],
        }

    executor = ThreadPoolExecutor(max_workers=2)
    with analysis_client(analysis_store, executor) as client, ExitStack() as stack:
        _enter_analysis_patches(stack, include_transcript=False)
        stack.enter_context(
            patch(
                "vocal_analyzer.engine.transcription.resolve_whisper_backend",
                side_effect=resolve_backend,
            )
        )
        stack.enter_context(
            patch(
                "vocal_analyzer.engine._whisper_mlx._require_mlx_whisper",
                return_value=SimpleNamespace(transcribe=transcribe),
            )
        )
        stack.enter_context(
            patch(
                "vocal_analyzer.engine.vowel_formants.extract_segment_formants",
                return_value=[],
            )
        )
        with executor:
            first = _upload(client, filename="first.wav", backend="mlx")
            second = _upload(client, filename="second.wav", backend="mlx")
            assert first.status_code == 200
            assert second.status_code == 200

        assert peak == 1
        for response in (first, second):
            job = client.get(f"/api/v1/jobs/{response.json()['job_id']}")
            assert job.status_code == 200
            assert job.json()["status"] == "done"
            result = job.json()["result"]
            assert result["transcript_status"]["state"] == "available"
            assert result["timeline"]["word_segments"] == [
                {"text": "hello", "start": 0.123, "end": 0.568},
            ]
        assert len(_session_items(client)) == 2
        assert client.get("/api/v1/config").status_code == 200
