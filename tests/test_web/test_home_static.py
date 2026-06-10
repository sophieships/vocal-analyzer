"""Static wiring coverage for the Home surface (home.js).

home.js is DOM-heavy, so (like test_practice_static.py) these tests pin the
contract-critical wiring as source assertions; the pure ordering/threshold
math lives in home-math.js and is node-tested in test_home_math_js.py.
"""

from __future__ import annotations

from pathlib import Path

STATIC_DIR = Path("src/vocal_analyzer/web/static")


def test_home_practice_fetch_fails_loudly_and_keeps_cached_rows() -> None:
    """A 5xx from the practice-records fetch must hit the catch (the old !ok
    branch silently replaced already-rendered rows with []), and the catch
    must keep the cached list — Practice's save confirmation promises
    "View it on Home", so saved sessions can't blink out on a hiccup."""
    source = (STATIC_DIR / "home.js").read_text()

    assert 'throw new Error("practice records fetch failed (" + resp.status + ")")' in source
    assert "keeping the cached list" in source
    # The old swallow-and-blank idiom must not come back.
    assert "resp.ok ? resp.json() : { items: [] }" not in source
