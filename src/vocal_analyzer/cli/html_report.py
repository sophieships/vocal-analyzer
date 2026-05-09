"""Self-contained HTML report renderer for voice analysis results.

Produces a single HTML file with all CSS and SVG inline — no external
dependencies. Visualizations include gauge meters, spectrum bars, a radar
chart, a vowel-space scatter plot, and per-vowel bar charts.
"""

from __future__ import annotations

import html
import math
from datetime import datetime

from vocal_analyzer.cli._voice_quality_render import voice_quality_render_parts
from vocal_analyzer.engine.vowel_segments import VOWEL_CLASSES
from vocal_analyzer.models.profiles import get_profile
from vocal_analyzer.models.ranges import (
    ALL_RANGES,
    FORMANT_DISPERSION_RANGES,
    PITCH_RANGES,
    MetricRanges,
)
from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.summaries.metric_registry import (
    MetricCategory,
    MetricDisplay,
    build_metric_displays,
)
from vocal_analyzer.visualizations.vowel_charts import (
    VOWEL_DOT_COLORS,
    render_vowel_bars_svg,
    render_vowel_space_svg,
)

# ── Colour palette ──────────────────────────────────────────────────────
HTML_COLORS = {
    "masculine": "#4A90D9",
    "androgynous": "#E6C04A",
    "feminine": "#D94A8C",
}

# Maps a MetricDisplay.key to the MetricRanges.metric_name that describes
# its reference band. Kept keyed so renderer labels (e.g. "Resonance Proxy
# (Formant Dispersion)") can drift without breaking band lookups.
_PRIMARY_METRIC_LABELS: dict[str, str] = {
    "f0": PITCH_RANGES.metric_name,
    "formant_dispersion": FORMANT_DISPERSION_RANGES.metric_name,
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

/* Radar + vowel side by side */
.viz-row {{
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 1.2rem;
  margin: 1.2rem 0;
}}
@media (max-width: 800px) {{
  .viz-row {{ grid-template-columns: 1fr; }}
}}

/* Vowel bars */
.vowel-bars-wrap {{ position: relative; }}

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
.card, .gauge-card, .viz-row > div {{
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


def _svg_radar(
    metrics: list[tuple[str, float, MetricRanges]],
    size: int = 340,
) -> str:
    """Radar / spider chart with all metrics normalised to 0-1."""
    cx, cy = size / 2, size / 2
    r_max = size / 2 - 40
    n = len(metrics)
    if n == 0:
        return ""

    angle_step = 2 * math.pi / n

    def _point(idx: int, radius: float) -> tuple[float, float]:
        angle = -math.pi / 2 + idx * angle_step
        return cx + radius * math.cos(angle), cy + radius * math.sin(angle)

    # Grid rings
    grid_lines = []
    for frac in (0.25, 0.5, 0.75, 1.0):
        ring_r = frac * r_max
        pts = " ".join(
            f"{_point(i, ring_r)[0]:.1f},{_point(i, ring_r)[1]:.1f}"
            for i in range(n)
        )
        grid_lines.append(
            f'<polygon points="{pts}" fill="none" '
            f'stroke="{BORDER_SUBTLE}" stroke-width="0.5"/>'
        )
    for i in range(n):
        x, y = _point(i, r_max)
        grid_lines.append(
            f'<line x1="{cx:.1f}" y1="{cy:.1f}" '
            f'x2="{x:.1f}" y2="{y:.1f}" '
            f'stroke="{BORDER_SUBTLE}" stroke-width="0.5"/>'
        )

    # Androgynous zone fill
    andro_pts = " ".join(
        f"{_point(i, 0.5 * r_max)[0]:.1f},"
        f"{_point(i, 0.5 * r_max)[1]:.1f}"
        for i in range(n)
    )
    grid_lines.append(
        f'<polygon points="{andro_pts}" '
        f'fill="{HTML_COLORS["androgynous"]}" opacity="0.04"/>'
    )

    # Data polygon
    data_pts = []
    for i, (_, val, rng) in enumerate(metrics):
        pos = rng.position(val)
        px, py = _point(i, pos * r_max)
        data_pts.append(f"{px:.1f},{py:.1f}")
    data_polygon = (
        f'<polygon points="{" ".join(data_pts)}" '
        f'fill="{HTML_COLORS["androgynous"]}" fill-opacity="0.12" '
        f'stroke="{HTML_COLORS["androgynous"]}" stroke-width="1.5"/>'
    )

    # Data dots and labels
    dots = []
    labels = []
    for i, (name, val, rng) in enumerate(metrics):
        pos = rng.position(val)
        px, py = _point(i, pos * r_max)
        cls = rng.classify(val)
        color = HTML_COLORS[cls]
        dots.append(
            f'<circle cx="{px:.1f}" cy="{py:.1f}" r="4" '
            f'fill="{color}" stroke="{BG_DARK}" stroke-width="1.5">'
            f"<title>{_esc(name)}: {val:.1f} {rng.unit} "
            f"({cls})</title></circle>"
        )
        lx, ly = _point(i, r_max + 18)
        anchor = "middle"
        if lx < cx - 10:
            anchor = "end"
        elif lx > cx + 10:
            anchor = "start"
        short_name = name.split("(")[0].strip() if "(" in name else name
        if len(short_name) > 14:
            short_name = short_name[:12] + ".."
        labels.append(
            f'<text x="{lx:.1f}" y="{ly:.1f}" '
            f'text-anchor="{anchor}" font-size="10" '
            f'fill="{TEXT_SECONDARY}" '
            f'font-family="Menlo,Consolas,monospace">'
            f"{_esc(short_name)}</text>"
        )

    return (
        f'<svg viewBox="0 0 {size} {size}" width="100%" '
        f'style="max-width:{size}px" '
        f'aria-label="Voice profile radar chart">\n'
        + "\n".join(grid_lines) + "\n" + data_polygon + "\n"
        + "\n".join(dots) + "\n"
        + "\n".join(labels) + "\n</svg>"
    )


# Vowel-space and vowel-bars SVG builders live in the shared
# vocal_analyzer.visualizations.vowel_charts module so the web dashboard
# can render the same SVG without duplicating the layout math. The legacy
# private wrappers used to live here.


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

    profile = get_profile(result.goal_profile)
    return (
        f"<h1>{title}</h1>\n"
        f'<p class="meta">{_esc(result.audio_info.file_path)}</p>\n'
        f'<p class="meta">Recorded: {rec_str} <span>|</span> '
        f"Analyzed: {analysis_dt.strftime('%Y-%m-%d')}</p>\n"
        f'<p class="meta">Duration: {result.audio_info.duration_seconds:.1f}s '
        f"<span>|</span> {result.audio_info.sample_rate} Hz "
        f"<span>|</span> Voiced: {result.pitch.percentage_voiced:.0%}</p>\n"
        f'<p class="meta">Goal: {_esc(profile.display_name)}</p>\n'
    )


def _confidence_badge_html(metric: MetricDisplay) -> str:
    """Return a small muted badge when ``metric`` has non-high confidence."""
    confidence = metric.extras.get("confidence")
    if not isinstance(confidence, str) or confidence == "high":
        return ""
    return (
        f'<span class="confidence-badge" '
        f'style="color:#888;font-size:0.85em;margin-left:0.4em">'
        f"[{_esc(confidence)} confidence]</span>"
    )


def _html_gauges(metrics: list[MetricDisplay]) -> str:
    targets = {
        "f0": PITCH_RANGES,
        "formant_dispersion": FORMANT_DISPERSION_RANGES,
    }
    gauge_cards = []
    for metric in metrics:
        if metric.category is not MetricCategory.PRIMARY:
            continue
        if not metric.classification or metric.value is None:
            continue
        if metric.key in targets:
            rng = targets[metric.key]
            short = metric.label.split("(")[0].strip()
            badge = _confidence_badge_html(metric)
            gauge_cards.append(
                f'<div class="gauge-card">\n'
                f"<h3>{_esc(short)}{badge}</h3>\n"
                f"{_svg_gauge(metric.value, rng, short, metric.unit)}\n"
                f"</div>"
            )
    if not gauge_cards:
        return ""
    return '<div class="gauge-row">\n' + "\n".join(gauge_cards) + "\n</div>\n"


def _html_coherence(metrics: list[MetricDisplay]) -> str:
    """Render the F0/spectral-tilt coherence card, or empty when absent."""
    coherence = next(
        (m for m in metrics if m.category is MetricCategory.COHERENCE),
        None,
    )
    if coherence is None:
        return ""
    badge = _confidence_badge_html(coherence)
    return (
        '<h2>Coherence</h2>\n'
        '<div class="card">\n'
        f"  <h3>{_esc(coherence.label)}{badge}</h3>\n"
        f'  <p style="margin:0">{_esc(coherence.formatted_value)}</p>\n'
        "</div>\n"
    )


def _html_spectrum(metrics: list[MetricDisplay]) -> str:
    rows = []
    for metric in metrics:
        if metric.category is not MetricCategory.PRIMARY:
            continue
        if not metric.classification or metric.value is None:
            continue
        for rng in ALL_RANGES:
            if rng.metric_name == _PRIMARY_METRIC_LABELS.get(metric.key):
                badge = _confidence_badge_html(metric)
                rows.append(
                    f'<div class="spectrum-row">\n'
                    f'  <div class="spectrum-label">'
                    f"{_esc(metric.label)}{badge}</div>\n"
                    f'  <div class="spectrum-bar-wrap">'
                    f"{_svg_spectrum_bar(metric.value, rng)}</div>\n"
                    f'  <div class="spectrum-value">'
                    f"{metric.value:.1f} {metric.unit}</div>\n"
                    f"</div>"
                )
                break
    # Reference-band legend. The segments describe the band an acoustic
    # cue falls within, not a classification of the speaker.
    legend = (
        '<div class="legend">'
        f'<span style="color:{TEXT_PRIMARY}">Reference bands:</span>'
        f'<span><span class="legend-dot" '
        f'style="background:{HTML_COLORS["masculine"]}"></span>'
        f"Masculine</span>"
        f'<span><span class="legend-dot" '
        f'style="background:{HTML_COLORS["androgynous"]}"></span>'
        f"Androgynous</span>"
        f'<span><span class="legend-dot" '
        f'style="background:{HTML_COLORS["feminine"]}"></span>'
        f"Feminine</span>"
        f'<span style="color:{TEXT_PRIMARY}">&#9670; = your cue</span>'
        f"</div>"
    )
    return (
        '<h2>Spectrum</h2>\n'
        '<div class="card">\n'
        + "\n".join(rows) + "\n" + legend + "\n</div>\n"
    )


def _html_radar(metrics: list[MetricDisplay]) -> str:
    radar_metrics = []
    for metric in metrics:
        if metric.category is not MetricCategory.PRIMARY:
            continue
        if not metric.classification or metric.value is None:
            continue
        for rng in ALL_RANGES:
            if rng.metric_name == _PRIMARY_METRIC_LABELS.get(metric.key):
                radar_metrics.append((metric.label, metric.value, rng))
                break
    if not radar_metrics:
        return ""
    return (
        '<div class="card">\n<h3>Voice Profile</h3>\n'
        + _svg_radar(radar_metrics)
        + "\n</div>\n"
    )


def _html_vowel_space(result: AnalysisResult) -> str:
    if not result.formants.vowel_segments:
        return ""
    svg = render_vowel_space_svg(result)
    legend_items = []
    for vc_name, vc_data in VOWEL_CLASSES.items():
        color = VOWEL_DOT_COLORS.get(vc_name, TEXT_DIM)
        label = str(vc_data.get("label", vc_name))
        legend_items.append(
            f'<span><span class="legend-dot" '
            f'style="background:{color}"></span>'
            f"{_esc(label)}</span>"
        )
    return (
        '<div class="card">\n'
        '<h3>Vowel Space (F1 \u00d7 F2)</h3>\n'
        + svg
        + '\n<div class="legend">'
        + " ".join(legend_items) + "</div>\n</div>\n"
    )


def _html_vowel_bars(result: AnalysisResult) -> str:
    if not result.formants.vowel_summaries:
        return ""
    return (
        '<h2>Per-Vowel Resonance</h2>\n'
        '<div class="card vowel-bars-wrap">\n'
        + render_vowel_bars_svg(result)
        + "\n</div>\n"
    )


def _html_vowel_table(result: AnalysisResult) -> str:
    """Tabular vowel class breakdown."""
    summaries = result.formants.vowel_summaries
    if not summaries:
        return ""
    rows = []
    for vs in summaries:
        label = VOWEL_CLASSES.get(
            vs.vowel_class, {}
        ).get("label", vs.vowel_class)
        f3_str = (
            f"{vs.f3_median:.0f} Hz"
            if vs.f3_median is not None else "n/a"
        )
        rows.append(
            f"<tr><td>{_esc(str(label))}</td>"
            f'<td class="num">{vs.count}</td>'
            f'<td class="num">{vs.f1_median:.0f} Hz</td>'
            f'<td class="num">{vs.f2_median:.0f} Hz</td>'
            f'<td class="num">{f3_str}</td></tr>'
        )
    n_segs = len(result.formants.vowel_segments)
    return (
        '<div class="card card-alt">\n<table>\n'
        "<thead><tr><th>Vowel Class</th><th>Count</th>"
        "<th>F1</th><th>F2</th><th>F3</th></tr></thead>\n"
        "<tbody>\n" + "\n".join(rows) + "\n</tbody>\n</table>\n"
        f'<p style="font-size:0.78rem;color:{TEXT_DIM};'
        f'margin-top:0.5rem">'
        f"{n_segs} vowel segment{'s' if n_segs != 1 else ''} "
        f"detected, formants weighted by stability and duration."
        f"</p>\n</div>\n"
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
    expressiveness = (
        f"{result.pitch.std_dev_semitones:.1f} ST"
        if result.pitch.std_dev_semitones is not None
        else "unavailable in this saved result"
    )
    parts.append(f"<dt>Pitch expressiveness</dt><dd>{expressiveness}</dd>\n")
    parts.append("</dl>\n")

    if result.formants.whole_recording is not None:
        wr = result.formants.whole_recording
        parts.append("<h3>Whole-Recording Formants</h3>\n<dl>\n")
        parts.append(f"<dt>F1 median</dt><dd>{wr.f1_median:.1f} Hz</dd>\n")
        parts.append(f"<dt>F2 median</dt><dd>{wr.f2_median:.1f} Hz</dd>\n")
        parts.append(f"<dt>F3 median</dt><dd>{wr.f3_median:.1f} Hz</dd>\n")
        parts.append(
            "<dt>Formant dispersion</dt><dd>"
            f"{_format_optional_hz(wr.formant_dispersion_hz)}</dd>\n"
        )
        parts.append(
            "<dt>Estimated VTL</dt><dd>"
            f"{f'{wr.vtl_cm:.2f} cm' if wr.vtl_cm is not None else 'unavailable'}</dd>\n"
        )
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
    (
        voice_quality_label,
        voice_quality_value,
        voice_quality_note,
    ) = voice_quality_render_parts(result)
    parts.append(
        f"<dt>{_esc(voice_quality_label)}</dt><dd>{_esc(voice_quality_value)}</dd>\n"
    )
    if voice_quality_note is not None:
        parts.append(f"<dt>Voice-quality note</dt><dd>{_esc(voice_quality_note)}</dd>\n")
    parts.append(
        f"<dt>HNR</dt><dd>{result.harmonicity.mean_hnr_db:.1f} dB</dd>\n"
    )
    if result.voice_quality is not None and result.voice_quality.cpps_db is not None:
        parts.append(
            f"<dt>CPPS</dt><dd>{result.voice_quality.cpps_db:.1f} dB</dd>\n"
        )
    if result.voice_quality is not None:
        if result.voice_quality.alpha_ratio_db is not None:
            parts.append(
                "<dt>Alpha ratio (LTAS)</dt><dd>"
                f"{result.voice_quality.alpha_ratio_db:.1f} dB</dd>\n"
            )
        if result.voice_quality.hammarberg_index_db is not None:
            parts.append(
                "<dt>Hammarberg index</dt><dd>"
                f"{result.voice_quality.hammarberg_index_db:.1f} dB</dd>\n"
            )
        if result.voice_quality.spectral_slope_db_per_oct is not None:
            parts.append(
                "<dt>Spectral slope</dt><dd>"
                f"{result.voice_quality.spectral_slope_db_per_oct:.1f} dB/oct</dd>\n"
            )
        if result.voice_quality.jitter_local_percent is not None:
            parts.append(
                "<dt>Local jitter</dt><dd>"
                f"{result.voice_quality.jitter_local_percent:.3f}%</dd>\n"
            )
        if result.voice_quality.shimmer_local_percent is not None:
            parts.append(
                "<dt>Local shimmer</dt><dd>"
                f"{result.voice_quality.shimmer_local_percent:.3f}%</dd>\n"
            )
    parts.append("</dl>\n")

    if result.sibilants is not None:
        sibilants = result.sibilants
        parts.append("<h3>Sibilant-Like Fricatives</h3>\n<dl>\n")
        parts.append(
            "<dt>Center of gravity</dt><dd>"
            f"{sibilants.center_of_gravity_hz:.0f} Hz</dd>\n"
        )
        parts.append(
            f"<dt>Spread</dt><dd>{sibilants.spread_hz:.0f} Hz</dd>\n"
        )
        parts.append(
            f"<dt>Skewness</dt><dd>{sibilants.skewness:.3f}</dd>\n"
        )
        parts.append(
            f"<dt>Kurtosis</dt><dd>{sibilants.kurtosis:.3f}</dd>\n"
        )
        parts.append(
            "<dt>Coverage</dt><dd>"
            f"{sibilants.segment_count} segment"
            f"{'s' if sibilants.segment_count != 1 else ''}, "
            f"{sibilants.total_duration_s:.3f} s ({sibilants.method})</dd>\n"
        )
        parts.append("</dl>\n")

    if result.speaker_similarity is not None:
        ss = result.speaker_similarity
        parts.append(
            "<h3>Speaker Similarity <small>(descriptive cue)</small></h3>\n"
        )
        parts.append("<dl>\n")
        parts.append(
            "<dt>Cosine similarity</dt>"
            f"<dd>{ss.cosine_similarity:.3f}</dd>\n"
        )
        parts.append(
            f"<dt>Reference</dt><dd><code>{_esc(ss.reference_name)}</code></dd>\n"
        )
        parts.append(
            "<dt>Embedding model</dt>"
            f"<dd>{_esc(ss.embedding_model_name)}"
            f"@{_esc(ss.embedding_model_version)}</dd>\n"
        )
        if (
            ss.embedding_model_name != ss.reference_model_name
            or ss.embedding_model_version != ss.reference_model_version
        ):
            parts.append(
                "<dt>Reference model</dt>"
                f"<dd>{_esc(ss.reference_model_name)}"
                f"@{_esc(ss.reference_model_version)}</dd>\n"
            )
        parts.append("</dl>\n")
        parts.append(
            '<p class="caveat">Descriptive tracking cue against your own '
            "enrolled reference. Not speaker verification, not a judgement "
            "of the voice, and not a substitute for acoustic measures.</p>\n"
        )

    parts.append("</div>\n")
    return "".join(parts)


def _html_summary_panel(summary: str) -> str:
    """Render the data-only summary paragraph as a standalone panel.

    Coaching prose used to live here as per-metric blockquotes; that surface
    has been removed in favor of the dashboard's tooltip-driven data view.
    The summary paragraph is still data-oriented (it describes pitch /
    resonance / voice-quality findings) and stays visible.
    """
    return (
        '<div class="summary-panel">\n'
        "<h3>Summary</h3>\n"
        f"<p>{_esc(summary)}</p>\n"
        "</div>\n"
    )


def _html_footer() -> str:
    return "</body>\n</html>\n"


# ── Public API ──────────────────────────────────────────────────────────

def render_html(
    result: AnalysisResult,
    summary: str,
    *,
    label: str | None = None,
    metrics: list[MetricDisplay] | None = None,
) -> str:
    """Render the full analysis as a self-contained HTML document.

    Returns the HTML string; the caller is responsible for writing it to disk.

    ``metrics`` is the canonical metric registry payload — when omitted,
    :func:`build_metric_displays` is invoked on ``result``. Passing it
    explicitly lets the web layer reuse the metric_displays it already
    serialised into the API response without rebuilding them.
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

    if metrics is None:
        metrics = build_metric_displays(result)

    has_vowel_data = bool(result.formants.vowel_segments)

    sections = [
        _html_head(page_title),
        _html_header(result, label),
        _html_gauges(metrics),
        _html_coherence(metrics),
        _html_spectrum(metrics),
    ]

    # Radar + vowel space side by side, or radar alone
    radar = _html_radar(metrics)
    vowel_space = _html_vowel_space(result) if has_vowel_data else ""
    if radar and vowel_space:
        sections.append(
            f'<div class="viz-row">\n{radar}\n{vowel_space}\n</div>\n'
        )
    elif radar:
        sections.append(radar)

    if has_vowel_data:
        sections.append(_html_vowel_bars(result))
        sections.append(_html_vowel_table(result))

    sections += [
        _html_detailed(result),
        _html_summary_panel(summary),
        _html_footer(),
    ]

    return "".join(sections)
