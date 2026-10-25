"""The design tokens timeline.ts refreshPalette reads exist in both themes."""

from __future__ import annotations

import re
from pathlib import Path

TIMELINE_JS = Path("web/app/studio/timeline.ts")


def test_timeline_palette_tokens_exist_in_both_themes() -> None:
    """refreshPalette hardcodes design-token names; a rename that drops a token
    from a theme would silently leave a mixed-theme canvas (the fallback path
    keeps the dark value). Every referenced token must still exist in BOTH theme
    blocks.

    The format is no longer constrained to plain hex: refreshPalette now
    normalizes any CSS colour (oklch(), color-mix(), named) via getComputedStyle
    (#352), so a token may legitimately move off hex. This guard is deliberately
    kept — the valuable drift check is "the token exists in both themes", not
    "it is hex" — and warns loudly (console.warn) at runtime if a token still
    fails to resolve."""
    timeline = TIMELINE_JS.read_text()
    tokens_css = (Path("src/vocal_analyzer/web/static") / "tokens.css").read_text()

    refresh = timeline[
        timeline.index("function refreshPalette") : timeline.index("// Pure axis-label layout")
    ]
    names = set(re.findall(r'"(--[a-z0-9-]+)"', refresh))
    assert names, "refreshPalette no longer names any tokens — update this test"

    # Every block opened by the light selector LINE (the header comment also
    # mentions it) is light; the rest of the file is dark. No block nests.
    light_pattern = re.compile(r'^\[data-theme="light"\] \{[^}]*\}', re.MULTILINE)
    light_block = "\n".join(light_pattern.findall(tokens_css))
    dark_block = light_pattern.sub("", tokens_css)
    assert light_block, "tokens.css has no light theme block"
    for name in sorted(names):
        for block, label in ((dark_block, "dark"), (light_block, "light")):
            declarations = re.findall(re.escape(name) + r":\s*([^;]+);", block)
            assert declarations and declarations[0].strip(), (
                f"{name} (used by timeline.ts refreshPalette) is missing from the "
                f"{label} theme tokens"
            )
