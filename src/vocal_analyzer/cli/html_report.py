"""Self-contained HTML report renderer for voice analysis results.

Produces a single HTML file with all CSS and SVG inline — no external
dependencies. Visualizations include gauge meters, spectrum bars, a radar
chart, a vowel-space scatter plot, and per-vowel bar charts.
"""

from __future__ import annotations

import html
from datetime import datetime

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
.card {{
  animation: fadeUp 0.5s ease both;
}}
"""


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
        _html_detailed(result),
        _html_insights(insights, summary),
        _html_footer(),
    ]

    return "".join(sections)
