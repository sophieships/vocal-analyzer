"""The F1-F3 support of a saved track whose first two times are far apart.

Stored times recover the frame step: each time difference counts as the whole number of
median differences it is closest to. A gap at the start must not be read as the usual step,
or a take with too little speech would show a resonance it does not support.
"""

from __future__ import annotations

import pytest

from vocal_analyzer.summaries.timeline_resonance import f1_f3_resonance


@pytest.mark.parametrize(
    ("times", "support_s", "value_hz", "reason"),
    [
        # Differences 0.4, 0.1, 0.1 with median 0.1: 4 + 1 + 1 = 6 frames over 0.6 s, so the
        # step is 0.1 s and four usable rows give 0.4 s, under the 0.5 s a summary needs.
        ((0.0, 0.4, 0.5, 0.6), 0.4, None, "short_support"),
        # One more row: 7 frames over 0.7 s, and five usable rows give 0.5 s.
        ((0.0, 0.4, 0.5, 0.6, 0.7), 0.5, 1000.0, None),
    ],
)
def test_a_gap_at_the_start_does_not_lengthen_the_support(times, support_s, value_hz, reason):
    resonance = f1_f3_resonance({"formant_tracks": [[t, 500, 1500, 2500] for t in times]})

    # (2500 - 500) / 2 on every row.
    assert resonance.series == [(t, 1000.0) for t in times]
    assert resonance.summary.support_s == support_s
    assert resonance.summary.value_hz == value_hz
    assert resonance.summary.unavailable_reason == reason
