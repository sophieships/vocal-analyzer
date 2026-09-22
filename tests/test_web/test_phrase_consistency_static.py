"""Static wiring coverage for the phrase-consistency chips (phrase-consistency.js
+ app.js). The DOM render + pure math are covered by test_phrase_consistency_dom.py
and test_phrase_logic_js.py; these source assertions pin the additive mount and
the render/clear wiring in the result pipeline."""

from __future__ import annotations

from pathlib import Path

STATIC_DIR = Path("src/vocal_analyzer/web/static")


def test_chips_are_additive_dom_over_the_transcript() -> None:
    source = Path("web/app/studio/phrase-consistency.ts").read_text()

    # Inserted before the transcript card, not injected into it (no rewrite).
    assert 'document.getElementById("transcript-card")' in source
    assert "transcriptCard.parentNode.insertBefore(card, transcriptCard)" in source
    # No band or no voiced phrases -> nothing renders (keeps the golden clean).
    assert "if (!reads.length) return;" in source
    # Never rust: accents are azure / amber only.
    assert "drifted" in source


def test_app_renders_and_clears_phrase_chips() -> None:
    source = (STATIC_DIR / "app.js").read_text()

    assert "window.VocalAnalyzerPhraseChips.render(result)" in source
    # Cleared on teardown so a stale read never lingers under the next take.
    assert "window.VocalAnalyzerPhraseChips.clear()" in source
