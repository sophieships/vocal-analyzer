"""Compare the worker's word diff and timing to the installed save rule."""

import json
import subprocess

import pytest

from vocal_analyzer.models.edited_transcript import (
    EditedTranscript,
    PlacedWord,
    apply_transcript_edit,
)


@pytest.mark.requires_node
@pytest.mark.live_python
def test_browser_times_words_like_installed():
    words = [
        {"text": " P", "start": 0, "end": 0.1, "probability": 0.42},
        {"text": ".D.", "start": 0.1, "end": 0.5, "joins_previous": True},
        {"text": "again", "start": 1, "end": 2},
        {"text": "again", "start": 5, "end": 6},
    ]
    transcript = {"transcript": {"segments": words}}
    previous = EditedTranscript.from_dict(
        {
            "schema": 1,
            "edited_at": "2026-11-01T00:00:00Z",
            "words": [],
            "whisper_words": words,
            "consumed_by": {"method_version": "1", "job_id": "rerun", "at": "2026-11-01T01:00:00Z"},
        }
    )
    cases = [
        (None, transcript, ["P.D.", "again", "again"]),
        (None, transcript, [("again", 5, 6)]),
        (None, transcript, ["P.D.", "again", "new", ("🌙", 1, 4), ("words", 4, 7), "again"]),
        (None, transcript, ["P.D.", "again", "a", "again", "b"]),
        (None, transcript, ["hi", "there", "friend"]),
        (None, {"timeline": {"word_segments": words}}, ["again", "P.D."]),
        (None, None, [("a", 1, 1.125), ("b", 1, 1.125), ("hi", 4, 5)]),
        (previous, None, ["P.D.", "again", "there"]),
        (previous, None, []),
    ]
    inputs, expected = [], []
    for prior, result, typed in cases:
        placed = [PlacedWord(w) if isinstance(w, str) else PlacedWord(*w) for w in typed]
        inputs.append(
            {
                "previous": prior.to_dict() if prior else None,
                "result": result,
                "words": [vars(w) for w in placed],
            }
        )
        expected.append(apply_transcript_edit(prior, result, placed, edited_at="now").to_dict())
    actual = subprocess.check_output(
        [
            "node_modules/.bin/tsx",
            "-e",
            """
        import {applyTranscriptEdit} from './web/app/worker/transcript-edit';
        import {readFileSync} from 'node:fs';
        const cases = JSON.parse(readFileSync(0, 'utf8'));
        console.log(JSON.stringify(cases.map(c => ({...applyTranscriptEdit(c), edited_at:'now'}))));
        """,
        ],
        input=json.dumps(inputs),
        text=True,
    )
    assert json.loads(actual) == expected
