"""Static wiring coverage for the Studio detail pane (studio.js).

studio.js is DOM-heavy, so (per project convention) the contract-critical
wiring is pinned as source assertions; the pure helpers live in
studio-logic.js and are node-tested in test_studio_logic_js.py.
"""

from __future__ import annotations

from pathlib import Path

STATIC_DIR = Path("src/vocal_analyzer/web/static")


def test_perception_spectrum_honors_the_gender_coding_toggle() -> None:
    """Settings promises gender coding off means "raw values and your own
    target band only" — and the masculine/androgynous/feminine spectrum IS
    that overlay. The rows must be gated on codingOn (they used to render
    from `ranges` unconditionally, so the toggle never touched them), with
    the footnote saying where the target band still shows."""
    source = (STATIC_DIR / "studio.js").read_text()

    assert "if (codingOn && hasBands(ranges.pitch))" in source
    assert "if (codingOn && hasBands(ranges.formant_dispersion))" in source
    assert "Reference bands hidden" in source
    assert "var spectrumFootnote = codingOn" in source
