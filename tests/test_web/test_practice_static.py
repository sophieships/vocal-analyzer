"""Remaining source checks for the Practice surface.

The Practice take lifecycle is behaviour-tested in test_practice_flow_js.py,
test_home_practice_dom.py and test_practice_watcher_js.py. What is left here
depends on the compiled stylesheet, which jsdom cannot apply (its CSS parser
rejects the Tailwind bundle), so it stays a source check until a real-browser
test covers it (#602).
"""

from __future__ import annotations

from pathlib import Path


def test_blind_feedback_veils_the_trace_and_session_scores() -> None:
    """Blind veils every live pitch readout, not just the gauge zone: the
    trace section and the session score cells hide with it (the tallies keep
    accruing; the recap shows them after)."""
    source = Path("web/app/practice.ts").read_text()
    css = Path("web/ui-src/input.css").read_text()
    assert '.va-practice[data-fb="blind"] section[data-block="trace"]' in css
    assert '.va-practice[data-fb="blind"] .session-cells' in css
    assert 'class: "session-cells rule mt-5 pt-5"' in source
