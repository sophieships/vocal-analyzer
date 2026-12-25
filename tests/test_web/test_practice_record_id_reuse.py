"""An id that already holds a practice take is never quietly given to a different one."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from vocal_analyzer.web.practice_records import (
    PracticeRecordConflictError,
    append_practice_record,
    load_practice_records,
)

_TAKE: dict[str, Any] = {
    "record_id": "take",
    "duration_seconds": 30.0,
    "percent_in_target": 50.0,
    "phrase_text": "good morning",
    "chain_vowel": "a",
    "chain_index": 1,
    "chain_step": 1,
}


@pytest.mark.parametrize(
    "difference",
    [
        pytest.param({"duration_seconds": 31.0}, id="duration"),
        pytest.param({"phrase_text": "good night"}, id="phrase"),
        pytest.param({"chain_index": 2}, id="chain-position"),
    ],
)
def test_a_second_take_under_a_used_id_is_refused_and_the_first_kept(
    tmp_path: Path, difference: dict[str, Any]
) -> None:
    path = tmp_path / "practice.db"
    first, created = append_practice_record(
        **_TAKE, timestamp="2026-06-04T10:00:00+00:00", path=path
    )
    assert created

    with pytest.raises(PracticeRecordConflictError):
        append_practice_record(
            **{**_TAKE, **difference}, timestamp="2026-06-04T10:05:00+00:00", path=path
        )

    assert load_practice_records(path) == [first]
