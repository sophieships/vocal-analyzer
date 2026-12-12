"""Vowel space scatter and per-vowel F2 bar chart SVG builders.

These were originally private helpers inside ``cli/html_report.py``. They
moved here so the web dashboard can render the same SVG without
duplicating the math, keeping the standalone HTML export and the live
dashboard pixel-identical.
"""

from __future__ import annotations

import html

from vocal_analyzer.engine.vowel_segments import VOWEL_CLASSES, vowel_class_label
from vocal_analyzer.models.results import AnalysisResult

VOWEL_DOT_COLORS: dict[str, str] = {
    "close-front": "#7ECFB0",
    "mid-front": "#E6C04A",
    "open": "#E8845C",
    "mid-back": "#4A90D9",
    "close-back": "#9B72CF",
    "mid-central": "#D94A8C",
}

_TEXT_SECONDARY = "#8B8FA3"
_TEXT_DIM = "#555B6E"
_BORDER_SUBTLE = "#2A2E3D"


def render_vowel_space_svg(
    result: AnalysisResult | None,
    *,
    size: int = 400,
) -> str:
    """F1 by F2 scatter chart in the traditional vowel-trapezoid orientation.

    Returns an empty string when no vowel segments are available so callers
    can keep the "no chart, no card" decision uniform across surfaces.
    """
    # The catalog needs the static chart with a slot for measured values.
    segments = result.formants.vowel_segments if result is not None else []
    if result is not None and not segments:
        return ""

    f2_min, f2_max = 800, 2800
    f1_min, f1_max = 200, 900
    pad = 45

    def _map(f1: float, f2: float) -> tuple[float, float]:
        x = pad + (f2_max - f2) / (f2_max - f2_min) * (size - 2 * pad)
        y = pad + (f1 - f1_min) / (f1_max - f1_min) * (size - 2 * pad)
        return x, y

    grid: list[str] = []
    for f2_tick in range(1000, 2800, 400):
        x, _ = _map(0, f2_tick)
        grid.append(
            f'<line x1="{x:.0f}" y1="{pad}" '
            f'x2="{x:.0f}" y2="{size - pad}" '
            f'stroke="{_BORDER_SUBTLE}" stroke-width="0.5"/>'
        )
        grid.append(
            f'<text x="{x:.0f}" y="{size - pad + 14}" '
            f'text-anchor="middle" font-size="9" '
            f'fill="{_TEXT_DIM}" '
            f'font-family="Menlo,Consolas,monospace">'
            f"{f2_tick}</text>"
        )
    for f1_tick in range(300, 900, 200):
        _, y = _map(f1_tick, 0)
        grid.append(
            f'<line x1="{pad}" y1="{y:.0f}" '
            f'x2="{size - pad}" y2="{y:.0f}" '
            f'stroke="{_BORDER_SUBTLE}" stroke-width="0.5"/>'
        )
        grid.append(
            f'<text x="{pad - 6}" y="{y + 3:.0f}" '
            f'text-anchor="end" font-size="9" '
            f'fill="{_TEXT_DIM}" '
            f'font-family="Menlo,Consolas,monospace">'
            f"{f1_tick}</text>"
        )

    # Axis labels. The em-space is written as a literal U+2003 instead of
    # the HTML `&emsp;` named entity because the dashboard injects this SVG
    # via DOMParser('image/svg+xml'), which is strict XML and only knows
    # the five built-in entities (&amp; &lt; &gt; &apos; &quot;). The named
    # `&emsp;` entity is HTML-only and made the parser bail out on the
    # whole chart, falling back to the textual error rendering.
    grid.append(
        f'<text x="{size / 2}" y="{size - 4}" '
        f'text-anchor="middle" font-size="10" '
        f'fill="{_TEXT_SECONDARY}" '
        f'font-family="Menlo,Consolas,monospace">'
        f"F2 (Hz) \u2190 front \u2003 back \u2192</text>"
    )
    grid.append(
        f'<text x="10" y="{size / 2}" text-anchor="middle" '
        f'font-size="10" fill="{_TEXT_SECONDARY}" '
        f'font-family="Menlo,Consolas,monospace" '
        f'transform="rotate(-90 10 {size / 2})">'
        f"F1 (Hz) \u2191 close \u2003 open \u2193</text>"
    )

    # Reference centers. Cluster circles render behind the data; the class
    # labels render on TOP of the dots (after them) with a dark halo so they
    # stay legible where vowel clusters overlap the scatter.
    ref_marks: list[str] = []
    ref_labels: list[str] = []
    for vc_name, vc_data in VOWEL_CLASSES.items():
        f1c = float(vc_data["f1_center"])
        f2c = float(vc_data["f2_center"])
        rx, ry = _map(f1c, f2c)
        color = VOWEL_DOT_COLORS.get(vc_name, _TEXT_DIM)
        short_label = str(vc_data.get("label", vc_name))
        short_label = short_label.split("(")[0].strip()
        ref_marks.append(
            f'<circle cx="{rx:.1f}" cy="{ry:.1f}" r="12" fill="{color}" opacity="0.12"/>'
        )
        ref_labels.append(
            f'<text x="{rx:.1f}" y="{ry - 14:.1f}" '
            f'text-anchor="middle" font-size="8" '
            f'fill="{color}" paint-order="stroke" '
            f'stroke="#0E1014" stroke-width="2.5" stroke-linejoin="round" '
            f'font-family="Menlo,Consolas,monospace">'
            f"{html.escape(short_label)}</text>"
        )

    dots: list[str] = []
    for seg in segments:
        sx, sy = _map(seg.f1, seg.f2)
        color = VOWEL_DOT_COLORS.get(seg.vowel_class, _TEXT_DIM)
        dot_r = 2.5 + seg.stability_score * 2.5
        dots.append(
            f'<circle cx="{sx:.1f}" cy="{sy:.1f}" '
            f'r="{dot_r:.1f}" fill="{color}" opacity="0.65">'
            f"<title>{seg.vowel_class}: "
            f"F1={seg.f1:.0f} F2={seg.f2:.0f} "
            f"(stability={seg.stability_score:.2f})"
            f"</title></circle>"
        )

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'viewBox="0 0 {size} {size}" width="100%" '
        f'style="max-width:{size}px" '
        f'aria-label="Vowel space scatter chart">\n'
        + "\n".join(grid)
        + "\n"
        + "\n".join(ref_marks)
        + "\n"
        + ("\n".join(dots) if result is not None else "{dots}")
        + "\n"
        + "\n".join(ref_labels)
        + "\n</svg>"
    )


def render_vowel_bars_svg(
    result: AnalysisResult | None,
    *,
    width: int = 500,
    height: int = 220,
) -> str:
    """Per-vowel F2 grouped bar chart for descriptive resonance review.

    Returns an empty string when no vowel summaries are available.
    """
    # The catalog needs the static chart with a slot for measured values.
    summaries = result.formants.vowel_summaries if result is not None else []
    if result is not None and not summaries:
        return ""

    pad_l, pad_r, pad_t, pad_b = 50, 20, 20, 40
    chart_w = width - pad_l - pad_r
    chart_h = height - pad_t - pad_b

    f2_lo, f2_hi = 800, 2400
    f2_span = f2_hi - f2_lo

    def _y(f2: float) -> float:
        return pad_t + chart_h - (f2 - f2_lo) / f2_span * chart_h

    y_ticks: list[str] = []
    for tick in range(1000, 2400, 400):
        y = _y(tick)
        y_ticks.append(
            f'<line x1="{pad_l}" y1="{y:.1f}" '
            f'x2="{pad_l + chart_w}" y2="{y:.1f}" '
            f'stroke="{_BORDER_SUBTLE}" stroke-width="0.5"/>'
        )
        y_ticks.append(
            f'<text x="{pad_l - 6}" y="{y + 3:.1f}" '
            f'text-anchor="end" font-size="9" '
            f'fill="{_TEXT_DIM}" '
            f'font-family="Menlo,Consolas,monospace">'
            f"{tick}</text>"
        )

    n = len(summaries)
    bar_group_w = chart_w / max(n, 1)
    bar_w = min(bar_group_w * 0.6, 50)
    bars: list[str] = []
    for i, vs in enumerate(summaries):
        bx = pad_l + i * bar_group_w + (bar_group_w - bar_w) / 2
        bar_top = _y(vs.f2_median)
        bar_bot = _y(f2_lo)
        bar_color = VOWEL_DOT_COLORS.get(vs.vowel_class, _TEXT_SECONDARY)
        bars.append(
            f'<rect x="{bx:.1f}" y="{bar_top:.1f}" '
            f'width="{bar_w:.1f}" '
            f'height="{bar_bot - bar_top:.1f}" '
            f'rx="3" fill="{bar_color}" opacity="0.75">'
            f"<title>{vs.vowel_class}: "
            f"F2={vs.f2_median:.0f} Hz</title></rect>"
        )
        bars.append(
            f'<text x="{bx + bar_w / 2:.1f}" '
            f'y="{bar_top - 5:.1f}" text-anchor="middle" '
            f'font-size="9" fill="{bar_color}" '
            f'font-family="Menlo,Consolas,monospace">'
            f"{vs.f2_median:.0f}</text>"
        )
        label = vowel_class_label(vs.vowel_class)
        short = label.split("(")[0].strip() if "(" in label else label
        bars.append(
            f'<text x="{bx + bar_w / 2:.1f}" '
            f'y="{height - pad_b + 14:.1f}" '
            f'text-anchor="middle" font-size="8" '
            f'fill="{_TEXT_SECONDARY}" '
            f'font-family="Menlo,Consolas,monospace">'
            f"{html.escape(short)}</text>"
        )

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'viewBox="0 0 {width} {height}" width="100%" '
        f'style="max-width:{width}px" '
        f'aria-label="Per-vowel F2 bar chart">\n'
        + "\n".join(y_ticks)
        + "\n"
        + ("\n".join(bars) if result is not None else "{bars}")
        + "\n</svg>"
    )
