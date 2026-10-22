"""Tests for parsing the realtime session start message."""

from __future__ import annotations

import pytest

from vocal_analyzer.web.realtime_start import finalize_intent_from_start_message


@pytest.mark.parametrize(
    ("finalize", "expected"),
    [
        ({"mode": "hold"}, (True, None)),
        ({"mode": "hold", "label": "  Pitch glide  "}, (True, "Pitch glide")),
        ({"mode": "hold", "label": "x" * 300}, (True, "x" * 120)),
        ({"mode": "hold", "label": 42}, (True, None)),
        ({"mode": "hold", "label": ""}, (True, None)),
        ({"mode": "submit"}, (False, None)),
        ({"mode": "Hold"}, (False, None)),  # exact match only
        ("hold", (False, None)),  # not a mapping
        (None, (False, None)),
    ],
)
def test_finalize_intent_parser_tolerates_malformed_blocks(finalize, expected) -> None:
    """Anything other than a well-formed {mode: 'hold'} keeps the default
    submit-on-stop behaviour; labels are trimmed, capped, and only strings."""
    payload = {"type": "start"}
    if finalize is not None:
        payload["finalize"] = finalize

    assert finalize_intent_from_start_message(payload) == expected
