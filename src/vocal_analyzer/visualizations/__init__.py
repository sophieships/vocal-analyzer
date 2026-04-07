"""Shared SVG chart builders consumed by multiple renderers.

These functions are deliberately format-agnostic — they take an
``AnalysisResult`` (or one of its formant components) and return a
self-contained SVG string. The HTML report embeds them inline, the web
dashboard receives the same SVG strings via the result API and injects
them into card containers, so both surfaces stay pixel-identical.
"""

from vocal_analyzer.visualizations.vowel_charts import (
    render_vowel_bars_svg,
    render_vowel_space_svg,
)

__all__ = ["render_vowel_bars_svg", "render_vowel_space_svg"]
