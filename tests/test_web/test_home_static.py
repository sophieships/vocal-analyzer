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


def test_home_recordings_renders_the_merged_activity_stream() -> None:
    """The merged list is the only surface saved practice appears on (the
    recent_practice block is retired), so the wiring from state to the
    node-tested merge (home-math.js mergedActivity) and on to practiceRow
    must hold — a renamed key or dropped branch would silently hide every
    saved session. The ordering itself is covered in test_home_math_js.py."""
    source = (STATIC_DIR / "home.js").read_text()

    assert "M.mergedActivity(ctx.state.sessions, ctx.state.practiceRecords)" in source
    assert "practiceRow(entry.item, entry.sessionId)" in source
    # Practice rows keep their metadata and read as practice, not recordings.
    assert 'rec.exercise || "Free practice"' in source
    assert 'text: "Practice"' in source


def test_home_linked_practice_rows_open_in_studio() -> None:
    """A practice take that saved a full analysis opens in Studio from its
    own row (mergedActivity folds the bare session row away); unlinked rows
    render no dead Open button."""
    source = (STATIC_DIR / "home.js").read_text()

    start = source.index("function practiceRow")
    practice_fn = source[start : source.index("function inflightRow")]
    assert "var open = !sessionId ? null :" in practice_fn
    assert 'text: "Open in Studio"' in practice_fn
    assert "window.VocalAnalyzerApp.openSession(sessionId)" in practice_fn
