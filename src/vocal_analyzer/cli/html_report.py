"""Self-contained HTML report renderer for voice analysis results.

Produces a single HTML file with all CSS and SVG inline — no external
dependencies. Visualizations include gauge meters, spectrum bars, a radar
chart, a vowel-space scatter plot, and per-vowel bar charts.
"""

from __future__ import annotations

import html
import math
from datetime import datetime

from vocal_analyzer.models.ranges import (
    ALL_RANGES,
    F2_RANGES,
    HNR_RANGES,
    PITCH_RANGES,
    MetricRanges,
)
from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.summaries.interpreter import Insight

# ── Colour palette ──────────────────────────────────────────────────────
HTML_COLORS = {
    "masculine": "#4A90D9",
    "androgynous": "#E6C04A",
    "feminine": "#D94A8C",
}

BG_DARK = "#0F1117"
BG_CARD = "#181B25"
BG_CARD_ALT = "#1E2230"
TEXT_PRIMARY = "#E8E9ED"
TEXT_SECONDARY = "#8B8FA3"
TEXT_DIM = "#555B6E"
BORDER_SUBTLE = "#2A2E3D"
ACCENT_GLOW = "rgba(214, 188, 90, 0.08)"


def _esc(text: str) -> str:
    return html.escape(str(text))


# ── CSS ─────────────────────────────────────────────────────────────────

_CSS = f"""\
@import url('data:text/css,');
:root {{
  --bg: {BG_DARK};
  --card: {BG_CARD};
  --card-alt: {BG_CARD_ALT};
  --text: {TEXT_PRIMARY};
  --text-2: {TEXT_SECONDARY};
  --text-dim: {TEXT_DIM};
  --border: {BORDER_SUBTLE};
  --masc: {HTML_COLORS["masculine"]};
  --andro: {HTML_COLORS["androgynous"]};
  --fem: {HTML_COLORS["feminine"]};
  --glow: {ACCENT_GLOW};
}}
*,*::before,*::after {{ box-sizing:border-box; margin:0; padding:0; }}
html {{ font-size:16px; -webkit-font-smoothing:antialiased; }}
body {{
  font-family: 'Palatino Linotype','Palatino','Georgia','Book Antiqua', serif;
  background: var(--bg);
  color: var(--text);
  line-height: 1.6;
  padding: 2rem 1rem 4rem;
  max-width: 1100px;
  margin: 0 auto;
}}
h1 {{
  font-size: 2rem;
  font-weight: 400;
  letter-spacing: 0.04em;
  margin-bottom: 0.25rem;
  color: var(--andro);
}}
h2 {{
  font-size: 1.15rem;
  font-weight: 600;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--text-2);
  margin: 2.5rem 0 1rem;
  border-bottom: 1px solid var(--border);
  padding-bottom: 0.4rem;
}}
h3 {{
  font-size: 1rem;
  font-weight: 600;
  color: var(--text);
  margin: 1.4rem 0 0.5rem;
}}
p, li {{ color: var(--text); }}
.meta {{
  font-size: 0.85rem;
  color: var(--text-2);
  margin-bottom: 0.2rem;
  font-family: 'Menlo','Consolas','Courier New', monospace;
}}
.meta span {{ color: var(--text-dim); }}

/* Cards */
.card {{
  background: var(--card);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 1.5rem;
  margin-bottom: 1.2rem;
}}
.card-alt {{ background: var(--card-alt); }}

/* Gauge row */
.gauge-row {{
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 1.2rem;
  margin: 1.2rem 0;
}}
@media (max-width: 700px) {{
  .gauge-row {{ grid-template-columns: 1fr; }}
}}
.gauge-card {{
  background: var(--card);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 1.2rem 1rem 0.8rem;
  text-align: center;
}}
.gauge-card h3 {{
  font-size: 0.8rem;
  letter-spacing: 0.1em;
  text-transform: uppercase;
  color: var(--text-2);
  margin: 0 0 0.6rem;
}}
.gauge-value {{
  font-size: 1.6rem;
  font-weight: 300;
  letter-spacing: 0.02em;
  margin-top: 0.3rem;
}}
.gauge-class {{
  font-size: 0.75rem;
  letter-spacing: 0.1em;
  text-transform: uppercase;
  margin-top: 0.15rem;
}}

/* Spectrum bars */
.spectrum-row {{
  display: flex;
  align-items: center;
  margin-bottom: 0.85rem;
  gap: 0.8rem;
}}
.spectrum-label {{
  width: 180px;
  flex-shrink: 0;
  font-size: 0.82rem;
  color: var(--text-2);
  text-align: right;
}}
.spectrum-bar-wrap {{
  flex: 1;
  max-width: 480px;
}}
.spectrum-value {{
  width: 90px;
  flex-shrink: 0;
  font-size: 0.82rem;
  font-family: 'Menlo','Consolas','Courier New', monospace;
  color: var(--text);
}}
@media (max-width: 600px) {{
  .spectrum-label {{ width: 110px; font-size: 0.75rem; }}
  .spectrum-value {{ width: 70px; font-size: 0.75rem; }}
}}

/* Legend */
.legend {{
  display: flex;
  gap: 1.2rem;
  align-items: center;
  font-size: 0.78rem;
  color: var(--text-dim);
  margin: 0.6rem 0 0.2rem;
  flex-wrap: wrap;
}}
.legend-dot {{
  display: inline-block;
  width: 10px;
  height: 10px;
  border-radius: 50%;
  margin-right: 4px;
  vertical-align: middle;
}}

/* Tables */
table {{
  width: 100%;
  border-collapse: collapse;
  font-size: 0.88rem;
}}
th {{
  text-align: left;
  font-weight: 600;
  font-size: 0.75rem;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--text-dim);
  padding: 0.5rem 0.6rem;
  border-bottom: 1px solid var(--border);
}}
td {{
  padding: 0.45rem 0.6rem;
  border-bottom: 1px solid var(--border);
  color: var(--text);
}}
tr:last-child td {{ border-bottom: none; }}
td.num {{
  text-align: right;
  font-family: 'Menlo','Consolas','Courier New', monospace;
  font-size: 0.82rem;
}}

/* Insights */
.insight {{
  margin-bottom: 1.2rem;
}}
.insight h3 {{ margin-bottom: 0.2rem; }}
.insight .explanation {{ color: var(--text-2); font-size:0.92rem; }}
.insight blockquote {{
  margin: 0.5rem 0 0 0;
  padding: 0.6rem 1rem;
  border-left: 3px solid var(--andro);
  background: var(--glow);
  border-radius: 0 6px 6px 0;
  font-size: 0.9rem;
  color: var(--text);
}}

/* Summary panel */
.summary-panel {{
  background: linear-gradient(135deg,
    rgba(74,144,217,0.06), rgba(217,74,140,0.06));
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 1.5rem;
  margin-top: 1.5rem;
  font-size: 0.95rem;
  line-height: 1.7;
}}

/* Detail list */
dl {{
  display: grid;
  grid-template-columns: auto 1fr;
  gap: 0.2rem 1rem;
  font-size: 0.88rem;
}}
dt {{ color: var(--text-2); }}
dd {{
  font-family: 'Menlo','Consolas','Courier New', monospace;
  font-size: 0.82rem;
}}

/* Animations */
@keyframes fadeUp {{
  from {{ opacity:0; transform:translateY(12px); }}
  to {{ opacity:1; transform:translateY(0); }}
}}
.card, .gauge-card {{
  animation: fadeUp 0.5s ease both;
}}
.gauge-card:nth-child(2) {{ animation-delay: 0.08s; }}
.gauge-card:nth-child(3) {{ animation-delay: 0.16s; }}
"""


# ── SVG helpers ─────────────────────────────────────────────────────────

def _svg_gauge(
    value: float,
    ranges: MetricRanges,
    label: str,
    unit: str,
    size: int = 200,
) -> str:
    """Circular arc gauge with coloured zones and needle."""
    cx, cy = size / 2, size / 2 + 10
    r = size / 2 - 18
    # Arc from 210° to -30° (240° sweep), going clockwise
    start_angle = 210
    sweep = 240

    full_low = ranges.masculine.low
    full_high = ranges.feminine.high
    full_span = full_high - full_low

    def _arc_point(angle_deg: float) -> tuple[float, float]:
        rad = math.radians(angle_deg)
        return cx + r * math.cos(rad), cy - r * math.sin(rad)

    def _arc_path(a_start: float, a_end: float) -> str:
        x1, y1 = _arc_point(a_start)
        x2, y2 = _arc_point(a_end)
        large = 1 if abs(a_start - a_end) > 180 else 0
        return (
            f"M {x1:.1f} {y1:.1f} "
            f"A {r:.1f} {r:.1f} 0 {large} 1 {x2:.1f} {y2:.1f}"
        )

    zones = [
        (ranges.masculine, HTML_COLORS["masculine"]),
        (ranges.androgynous, HTML_COLORS["androgynous"]),
        (ranges.feminine, HTML_COLORS["feminine"]),
    ]

    paths = []
    for zone, color in zones:
        if full_span == 0:
            continue
        frac_start = (zone.low - full_low) / full_span
        frac_end = (zone.high - full_low) / full_span
        a_s = start_angle - frac_start * sweep
        a_e = start_angle - frac_end * sweep
        paths.append(
            f'<path d="{_arc_path(a_s, a_e)}" fill="none" '
            f'stroke="{color}" stroke-width="10" '
            f'stroke-linecap="round" opacity="0.75">'
            f"<title>{zone.label}: "
            f"{zone.low:.0f}-{zone.high:.0f} {unit}</title></path>"
        )

    # Needle
    position = ranges.position(value)
    needle_angle = start_angle - position * sweep
    nx, ny = _arc_point(needle_angle)
    nr = r - 20
    nix = cx + nr * math.cos(math.radians(needle_angle))
    niy = cy - nr * math.sin(math.radians(needle_angle))
    needle_color = TEXT_PRIMARY
    paths.append(
        f'<line x1="{cx:.1f}" y1="{cy:.1f}" '
        f'x2="{nix:.1f}" y2="{niy:.1f}" '
        f'stroke="{needle_color}" stroke-width="2.5" '
        f'stroke-linecap="round"/>'
    )
    paths.append(
        f'<circle cx="{nx:.1f}" cy="{ny:.1f}" r="4" '
        f'fill="{needle_color}"/>'
    )
    paths.append(
        f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="4" fill="{TEXT_DIM}"/>'
    )

    classification = ranges.classify(value)
    cls_color = HTML_COLORS[classification]

    return (
        f'<svg viewBox="0 0 {size} {size}" width="100%" '
        f'style="max-width:{size}px" '
        f'aria-label="{label}: {value:.1f} {unit}">\n'
        + "\n".join(paths)
        + f"\n</svg>\n"
        f'<div class="gauge-value" style="color:{cls_color}">'
        f"{value:.1f} {unit}</div>\n"
        f'<div class="gauge-class" style="color:{cls_color}">'
        f"{classification.capitalize()}</div>"
    )


def _svg_spectrum_bar(
    value: float,
    ranges: MetricRanges,
    width: int = 480,
    height: int = 24,
) -> str:
    """Horizontal spectrum bar with three coloured zones and diamond."""
    full_low = ranges.masculine.low
    full_high = ranges.feminine.high
    full_span = full_high - full_low
    if full_span == 0:
        return "<span>N/A</span>"

    bar_y = height / 2
    bar_h = 8
    rx = 4

    zones = [
        (ranges.masculine, HTML_COLORS["masculine"]),
        (ranges.androgynous, HTML_COLORS["androgynous"]),
        (ranges.feminine, HTML_COLORS["feminine"]),
    ]

    rects = []
    for zone, color in zones:
        x_start = (zone.low - full_low) / full_span * width
        x_end = (zone.high - full_low) / full_span * width
        rects.append(
            f'<rect x="{x_start:.1f}" y="{bar_y - bar_h / 2:.1f}" '
            f'width="{x_end - x_start:.1f}" height="{bar_h}" '
            f'rx="{rx}" fill="{color}" opacity="0.7">'
            f"<title>{zone.label}: "
            f"{zone.low:.0f}-{zone.high:.0f} {ranges.unit}</title>"
            f"</rect>"
        )

    pos = ranges.position(value)
    mx = max(6, min(width - 6, pos * width))
    ds = 6  # diamond size
    diamond = (
        f'<polygon points="'
        f"{mx:.1f},{bar_y - ds:.1f} "
        f"{mx + ds:.1f},{bar_y:.1f} "
        f"{mx:.1f},{bar_y + ds:.1f} "
        f"{mx - ds:.1f},{bar_y:.1f}"
        f'" fill="white" stroke="{BG_DARK}" stroke-width="1">'
        f"<title>{value:.1f} {ranges.unit}</title></polygon>"
    )

    return (
        f'<svg viewBox="0 0 {width} {height}" width="100%" '
        f'style="max-width:{width}px" '
        f'preserveAspectRatio="xMidYMid meet" '
        f'aria-label="{ranges.metric_name}: '
        f'{value:.1f} {ranges.unit}">\n'
        + "\n".join(rects) + "\n" + diamond + "\n</svg>"
    )


# ── Section builders ────────────────────────────────────────────────────

def _html_head(title: str) -> str:
    return (
        "<!DOCTYPE html>\n"
        f'<html lang="en">\n<head>\n'
        f"<meta charset=\"utf-8\">\n"
        f'<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{_esc(title)}</title>\n"
        f"<style>\n{_CSS}\n</style>\n"
        f"</head>\n<body>\n"
    )


def _html_header(result: AnalysisResult, label: str | None) -> str:
    analysis_dt = datetime.fromisoformat(result.timestamp)
    if result.audio_info.recording_date:
        rec_dt = datetime.fromisoformat(result.audio_info.recording_date)
        title_date = rec_dt.strftime("%Y.%m.%d")
        rec_str = rec_dt.strftime("%Y-%m-%d")
    else:
        title_date = analysis_dt.strftime("%Y.%m.%d")
        rec_str = "unknown"

    title = f"Voice Analysis \u2014 {title_date}"
    if label:
        title += f" {_esc(label)}"

    return (
        f"<h1>{title}</h1>\n"
        f'<p class="meta">{_esc(result.audio_info.file_path)}</p>\n'
        f'<p class="meta">Recorded: {rec_str} <span>|</span> '
        f"Analyzed: {analysis_dt.strftime('%Y-%m-%d')}</p>\n"
        f'<p class="meta">Duration: {result.audio_info.duration_seconds:.1f}s '
        f"<span>|</span> {result.audio_info.sample_rate} Hz "
        f"<span>|</span> Voiced: {result.pitch.percentage_voiced:.0%}</p>\n"
    )


def _html_gauges(insights: list[Insight]) -> str:
    targets = {
        "Fundamental Frequency (F0)": PITCH_RANGES,
        "Second Formant (F2)": F2_RANGES,
        "Harmonics-to-Noise Ratio": HNR_RANGES,
    }
    gauge_cards = []
    for insight in insights:
        if insight.metric_name in targets:
            rng = targets[insight.metric_name]
            short = insight.metric_name.split("(")[0].strip()
            if short == "Harmonics-to-Noise Ratio":
                short = "Voice Quality (HNR)"
            gauge_cards.append(
                f'<div class="gauge-card">\n'
                f"<h3>{_esc(short)}</h3>\n"
                f"{_svg_gauge(insight.value, rng, short, insight.unit)}\n"
                f"</div>"
            )
    if not gauge_cards:
        return ""
    return '<div class="gauge-row">\n' + "\n".join(gauge_cards) + "\n</div>\n"


def _html_spectrum(insights: list[Insight]) -> str:
    rows = []
    for insight in insights:
        for rng in ALL_RANGES:
            if rng.metric_name == insight.metric_name:
                rows.append(
                    f'<div class="spectrum-row">\n'
                    f'  <div class="spectrum-label">'
                    f"{_esc(insight.metric_name)}</div>\n"
                    f'  <div class="spectrum-bar-wrap">'
                    f"{_svg_spectrum_bar(insight.value, rng)}</div>\n"
                    f'  <div class="spectrum-value">'
                    f"{insight.value:.1f} {insight.unit}</div>\n"
                    f"</div>"
                )
                break
    legend = (
        '<div class="legend">'
        f'<span><span class="legend-dot" '
        f'style="background:{HTML_COLORS["masculine"]}"></span>'
        f"Masculine</span>"
        f'<span><span class="legend-dot" '
        f'style="background:{HTML_COLORS["androgynous"]}"></span>'
        f"Androgynous</span>"
        f'<span><span class="legend-dot" '
        f'style="background:{HTML_COLORS["feminine"]}"></span>'
        f"Feminine</span>"
        f'<span style="color:{TEXT_PRIMARY}">&#9670; = You</span>'
        f"</div>"
    )
    return (
        '<h2>Spectrum</h2>\n'
        '<div class="card">\n'
        + "\n".join(rows) + "\n" + legend + "\n</div>\n"
    )


def _format_optional_hz(value: float | None, *, precision: int = 1) -> str:
    return f"{value:.{precision}f} Hz" if value is not None else "unavailable"


def _html_detailed(result: AnalysisResult) -> str:
    parts = ['<h2>Detailed Results</h2>\n<div class="card">\n']

    parts.append("<h3>Pitch (F0)</h3>\n<dl>\n")
    parts.append(f"<dt>Mean</dt><dd>{result.pitch.mean:.1f} Hz</dd>\n")
    parts.append(f"<dt>Median</dt><dd>{result.pitch.median:.1f} Hz</dd>\n")
    range_str = f"{result.pitch.min:.1f} \u2013 {result.pitch.max:.1f} Hz"
    parts.append(f"<dt>Range</dt><dd>{range_str}</dd>\n")
    parts.append(f"<dt>Std Dev</dt><dd>{result.pitch.std_dev:.1f} Hz</dd>\n")
    parts.append("</dl>\n")

    if result.formants.whole_recording is not None:
        wr = result.formants.whole_recording
        parts.append("<h3>Whole-Recording Formants</h3>\n<dl>\n")
        parts.append(f"<dt>F1 median</dt><dd>{wr.f1_median:.1f} Hz</dd>\n")
        parts.append(f"<dt>F2 median</dt><dd>{wr.f2_median:.1f} Hz</dd>\n")
        parts.append(f"<dt>F3 median</dt><dd>{wr.f3_median:.1f} Hz</dd>\n")
        parts.append(f"<dt>Voiced frames</dt><dd>{wr.num_voiced_frames}</dd>\n")
        parts.append("</dl>\n")

    if result.formants.per_vowel is not None:
        agg = result.formants.per_vowel.aggregate
        parts.append("<h3>Per-Vowel Formants (Aggregate)</h3>\n<dl>\n")
        parts.append(f"<dt>F1</dt><dd>{agg.f1_median:.1f} Hz</dd>\n")
        parts.append(f"<dt>F2</dt><dd>{agg.f2_median:.1f} Hz</dd>\n")
        f3 = _format_optional_hz(agg.f3_median)
        parts.append(f"<dt>F3</dt><dd>{f3}</dd>\n")
        parts.append("</dl>\n")

    parts.append("<h3>Voice Quality</h3>\n<dl>\n")
    parts.append(
        f"<dt>HNR</dt><dd>{result.harmonicity.mean_hnr_db:.1f} dB</dd>\n"
    )
    parts.append("</dl>\n")

    parts.append("</div>\n")
    return "".join(parts)


def _html_insights(insights: list[Insight], summary: str) -> str:
    parts = ['<h2>Insights &amp; Suggestions</h2>\n']
    for insight in insights:
        if not insight.suggestion:
            continue
        parts.append(
            f'<div class="insight">\n'
            f"<h3>{_esc(insight.metric_name)}</h3>\n"
            f'<p class="explanation">{_esc(insight.explanation)}</p>\n'
            f"<blockquote>{_esc(insight.suggestion)}</blockquote>\n"
            f"</div>\n"
        )
    parts.append(
        f'<div class="summary-panel">\n'
        f"<h3>Summary</h3>\n"
        f"<p>{_esc(summary)}</p>\n"
        f"</div>\n"
    )
    return "".join(parts)


def _html_footer() -> str:
    return "</body>\n</html>\n"


# ── Public API ──────────────────────────────────────────────────────────

def render_html(
    result: AnalysisResult,
    insights: list[Insight],
    summary: str,
    label: str | None = None,
) -> str:
    """Render the full analysis as a self-contained HTML document.

    Returns the HTML string; the caller is responsible for writing it to disk.
    """
    analysis_dt = datetime.fromisoformat(result.timestamp)
    if result.audio_info.recording_date:
        rec_dt = datetime.fromisoformat(result.audio_info.recording_date)
        title_date = rec_dt.strftime("%Y.%m.%d")
    else:
        title_date = analysis_dt.strftime("%Y.%m.%d")

    page_title = f"Voice Analysis \u2014 {title_date}"
    if label:
        page_title += f" {label}"

    sections = [
        _html_head(page_title),
        _html_header(result, label),
        _html_gauges(insights),
        _html_spectrum(insights),
        _html_detailed(result),
        _html_insights(insights, summary),
        _html_footer(),
    ]

    return "".join(sections)
