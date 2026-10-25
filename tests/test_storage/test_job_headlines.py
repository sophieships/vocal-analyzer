"""The headline scalars a ``jobs.db`` row caches from its result blob."""

from __future__ import annotations

import pytest

from vocal_analyzer.storage.job_headlines import extract_headline_values


@pytest.mark.parametrize(
    "blob",
    [
        None,
        {},
        {"metrics": 5},  # non-list (corrupt) — must not raise / 500
        {"metrics": "nope"},
        {"metrics": [None, "x", {"key": "f0"}]},  # f0 present but value missing
        {"metrics": [{"key": "f0", "value": None}]},
    ],
)
def test_session_headlines_tolerates_malformed_blob(blob):
    # A missing/corrupt/valueless metric yields all-None headline scalars
    # (f0, formant_dispersion, pitch_expressiveness, duration_seconds).
    assert extract_headline_values(blob) == (None, None, None, None)
