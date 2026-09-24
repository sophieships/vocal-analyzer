"""Tests for rendered docs content: layout, sidebar ordering, templating.

These tests drive the actual build step against the real sources so any
content commit that breaks the pipeline fails CI. Per-page rendering tests
land in the content commits; this module pins the shared-layout invariants.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

# build_docs raises SystemExit at import time when its optional rendering deps
# are missing (the docs dependency group: `uv sync --group docs`). Skip this
# module cleanly in that case instead of aborting the whole pytest session with
# a collection-time INTERNALERROR.
pytest.importorskip("mistune")
pytest.importorskip("yaml")

from scripts import build_docs

REPO_ROOT = Path(__file__).resolve().parents[2]
EN_ROOT = REPO_ROOT / "docs" / "user" / "en"


@pytest.fixture
def built_site(tmp_path: Path) -> dict[str, str]:
    """Build the real docs corpus into a temp dir and return the manifest.

    Using the real sources (rather than a stub tree) surfaces regressions
    that only show up against the live content — missing frontmatter keys,
    unreferenced template vars, duplicate slugs, etc.
    """
    out = tmp_path / "build" / "en"
    manifest = build_docs.build(
        source_root=EN_ROOT,
        build_root=out,
        layout_path=build_docs.LAYOUT_PATH,
        nav_path=build_docs.NAV_PATH,
    )
    return {slug: (out / f"{slug}.html").read_text() for slug in manifest}


def test_index_contains_layout_markup(built_site: dict[str, str]) -> None:
    html = built_site["index"]
    assert "docs-sidebar" in html
    assert "docs-content" in html
    assert "Back to app" in html


def test_sidebar_reflects_nav_order(built_site: dict[str, str]) -> None:
    """Sidebar links appear in the order declared in ``_nav.yml``."""
    import yaml

    nav = yaml.safe_load((EN_ROOT / "_nav.yml").read_text())
    slug_order: list[str] = []
    for section in nav["sections"]:
        slug_order.extend(section["pages"])

    html = built_site["index"]
    positions = [html.find(f'href="/docs/{slug}"') for slug in slug_order]
    for slug, pos in zip(slug_order, positions, strict=True):
        assert pos > 0, f"Sidebar is missing a link for {slug!r}"
    # Strictly increasing positions mean no section was reordered.
    assert positions == sorted(positions), (
        "Sidebar order does not match _nav.yml — check section / page order."
    )


def test_every_internal_docs_link_targets_a_built_page(
    built_site: dict[str, str],
) -> None:
    """No page anywhere in the corpus links to a slug that would 404.

    The per-page tests assert that specific load-bearing cross-links exist;
    this sweep catches the inverse rot — a typo'd ``/docs/<slug>`` in any page
    body, including pages with no dedicated content test.
    """
    import re

    link = re.compile(r'href="/docs/([^"#?]+)"')
    for page_slug, html in built_site.items():
        for target in link.findall(html):
            assert target in built_site, (
                f"{page_slug!r} links to /docs/{target}, which is not a built "
                "page and would 404 in docs_router."
            )


def test_missing_frontmatter_fails_the_build(tmp_path: Path) -> None:
    src = tmp_path / "en"
    dst = tmp_path / "build"
    src.mkdir(parents=True)
    (src / "orphan.md").write_text("# No frontmatter here\n", encoding="utf-8")
    with pytest.raises(SystemExit) as excinfo:
        build_docs.build(source_root=src, build_root=dst)
    message = str(excinfo.value)
    assert "frontmatter" in message


def test_band_variable_substitution(tmp_path: Path) -> None:
    """Bands from models/ranges.py land in rendered pages verbatim."""
    src = tmp_path / "en"
    dst = tmp_path / "build"
    src.mkdir(parents=True)
    (src / "index.md").write_text(
        "---\n"
        "title: Bands Probe\n"
        "slug: index\n"
        "category: reference\n"
        "---\n"
        "\n"
        "Masculine pitch floor: {{ pitch_masculine_low }} {{ pitch_unit }}.\n",
        encoding="utf-8",
    )

    build_docs.build(source_root=src, build_root=dst, nav_path=tmp_path / "missing.yml")

    rendered = (dst / "index.html").read_text()
    from vocal_analyzer.models.ranges import PITCH_RANGES

    assert f"{PITCH_RANGES.masculine.low:g}" in rendered
    assert PITCH_RANGES.unit in rendered


def test_unknown_template_variable_fails_the_build(tmp_path: Path) -> None:
    src = tmp_path / "en"
    dst = tmp_path / "build"
    src.mkdir(parents=True)
    (src / "index.md").write_text(
        "---\n"
        "title: Broken\n"
        "slug: index\n"
        "category: reference\n"
        "---\n\n"
        "Unknown var {{ not_a_real_var }}\n",
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as excinfo:
        build_docs.build(source_root=src, build_root=dst, nav_path=tmp_path / "missing.yml")
    assert "not_a_real_var" in str(excinfo.value)


def test_every_built_page_has_single_h1(built_site: dict[str, str]) -> None:
    """Style guide rule: exactly one ``<h1>`` per page.

    The header chrome uses the same ``<h1>`` tag for the site title, so
    the total count is 2 per page (chrome + content). The invariant we
    really care about is that the *content area* does not double up,
    which we check by slicing to the main section.
    """
    for slug, html in built_site.items():
        main_start = html.find('<main class="docs-content">')
        main_end = html.find("</main>")
        assert main_start != -1 and main_end != -1, (
            f"Page {slug!r} is missing the docs-content main region."
        )
        content = html[main_start:main_end]
        content_h1 = content.lower().count("<h1")
        assert content_h1 == 1, (
            f"Page {slug!r} content region has {content_h1} <h1> elements — "
            "every page must have exactly one content H1."
        )


def test_layout_consumes_app_design_tokens(built_site: dict[str, str]) -> None:
    """Layout CSS should reuse the palette names from web/static/app.css.

    Drift here means the docs site will stop matching the dashboard's
    look. The token names (not the exact hex values, which may evolve)
    are the stable contract between the two surfaces.
    """
    html = built_site["index"]
    for token in ["--bg", "--card", "--text", "--accent", "--border"]:
        assert token in html, f"Docs layout should declare the shared design token {token!r}."
    # Palatino body + Menlo mono match the app chrome.
    assert "Palatino" in html
    assert "Menlo" in html


def test_docs_header_has_back_to_app_link(built_site: dict[str, str]) -> None:
    html = built_site["index"]
    assert 'href="/"' in html and "Back to app" in html


def test_app_header_has_docs_link() -> None:
    index_html = (
        REPO_ROOT / "src" / "vocal_analyzer" / "web" / "static" / "index.html"
    ).read_text()
    assert 'id="header-docs-link"' in index_html
    assert 'href="/docs/"' in index_html


def test_layout_collapses_sidebar_at_narrow_widths(built_site: dict[str, str]) -> None:
    """A responsive media query must collapse the sidebar to a single column at
    narrow widths (the exact breakpoint is a tunable, not a contract)."""
    html = built_site["index"]
    # The collapsed state changes the shell grid to a single column.
    assert "grid-template-columns: 1fr" in html


# ── Per-page rendering assertions ─────────────────────────────────────
# Each content commit adds a handful of assertions here so the commit is
# independently green. The assertions cover: (1) the page renders, (2)
# its expected title/heading phrase is present, (3) at least one of its
# internal links targets a real nav entry.


def _assert_page_renders(built_site: dict[str, str], slug: str, phrase: str) -> None:
    assert slug in built_site, f"Expected {slug!r} in built site."
    html = built_site[slug]
    assert phrase in html, f"Expected phrase {phrase!r} in rendered {slug!r} page."


def test_index_page(built_site: dict[str, str]) -> None:
    _assert_page_renders(built_site, "index", "Vocal Analyzer Docs")
    assert "/docs/what-is-vocal-analyzer" in built_site["index"]


def test_what_is_vocal_analyzer_page(built_site: dict[str, str]) -> None:
    _assert_page_renders(built_site, "what-is-vocal-analyzer", "Who it is for")
    assert "/docs/recording-tips" in built_site["what-is-vocal-analyzer"]


def test_recording_tips_page(built_site: dict[str, str]) -> None:
    _assert_page_renders(built_site, "recording-tips", "Sample rate")
    assert "16 kHz" in built_site["recording-tips"]


def test_first_analysis_page(built_site: dict[str, str]) -> None:
    _assert_page_renders(built_site, "first-analysis", "scan the Studio report")
    assert "/docs/interpreting-your-first-result" in built_site["first-analysis"]


def test_further_reading_page(built_site: dict[str, str]) -> None:
    html = built_site["further-reading"]
    _assert_page_renders(built_site, "further-reading", "voice teacher")
    # The research reading list must actually compile: a non-empty References
    # section with several citation-shaped entries (each carries a "(YYYY)"
    # year), rather than pinning specific author surnames that churn as the
    # list is curated.
    citations = re.findall(r"\((?:18|19|20)\d{2}\)", html)
    assert len(citations) >= 3, (
        f"Further reading should compile a reference list; "
        f"found {len(citations)} citation-shaped entries"
    )


def test_glossary_page(built_site: dict[str, str]) -> None:
    html = built_site["glossary"]
    _assert_page_renders(built_site, "glossary", "Glossary")
    for term in ["Cepstrum", "Formant", "HNR", "LPC", "Sibilant", "Semitone"]:
        assert term in html, f"Glossary should define {term!r}."


def test_faq_page(built_site: dict[str, str]) -> None:
    html = built_site["faq"]
    _assert_page_renders(built_site, "faq", "FAQ")
    # Load-bearing FAQ entries per the plan.
    for phrase in [
        "pitch look feminine",
        "different from",
        "recording quality",
        "realistic target",
        "across sessions",
    ]:
        assert phrase.lower() in html.lower(), f"FAQ should cover the {phrase!r} entry."


def test_troubleshooting_page(built_site: dict[str, str]) -> None:
    html = built_site["troubleshooting"]
    _assert_page_renders(built_site, "troubleshooting", "Troubleshooting")
    for phrase in ["sample_rate_below_16khz", "low_snr", "stuck", "unavailable"]:
        assert phrase in html, f"Troubleshooting should cover {phrase!r}."


def test_methodology_page_enumerates_warning_reason_codes(built_site: dict[str, str]) -> None:
    """Every reason code used by the analyzer must appear in methodology.md.

    Drift here means a new measurement condition shipped in the analyzer
    without a user-facing explanation. The canonical list lives in
    ``_build_metric_evidence`` docstring — we pin a representative set
    here rather than re-parsing the source code, because the docstring
    is the authoritative human-facing enumeration.
    """
    html = built_site["methodology"]
    for reason in [
        "sample_rate_below_16khz",
        "high_f0_burg_instability",
        "source_filter_coupling",
        "low_snr",
        "high_f0_suppression",
        "insufficient_usable_formants",
        "correction_failed",
        "perturbation_unavailable",
        "heuristic_detector",
        "descriptive_cue",
    ]:
        assert reason in html, f"Methodology page must enumerate reason code {reason!r}."
    # Named thresholds must match the actual Python constants so a
    # code change invalidates the docs value.
    from vocal_analyzer.engine.analyzer import (
        LOW_SAMPLE_RATE_SKIP_HZ,
        SNR_WARNING_THRESHOLD_DB,
    )
    from vocal_analyzer.engine.voice_quality import HIGH_F0_SUPPRESSION_HZ

    assert f"{LOW_SAMPLE_RATE_SKIP_HZ:_}".replace("_", " ") in html or (
        f"{LOW_SAMPLE_RATE_SKIP_HZ // 1000} kHz" in html
    )
    assert f"{HIGH_F0_SUPPRESSION_HZ:.0f}" in html
    assert f"{SNR_WARNING_THRESHOLD_DB:.0f}" in html


def test_profiles_page(built_site: dict[str, str]) -> None:
    html = built_site["profiles"]
    _assert_page_renders(built_site, "profiles", "goal profile")
    for key in [
        "feminine_reference",
        "masculine_reference",
        "androgynous_reference",
        "custom_tracking_only",
    ]:
        assert key in html, f"Profiles page should enumerate {key!r}."


def test_configuration_page(built_site: dict[str, str]) -> None:
    html = built_site["configuration"]
    _assert_page_renders(built_site, "configuration", "Pitch floor")
    for phrase in ["75 Hz", "600 Hz", "Whisper", "Sibilant"]:
        assert phrase in html, f"Configuration page should cover {phrase!r}."


def test_dashboard_walkthrough_page(built_site: dict[str, str]) -> None:
    html = built_site["dashboard"]
    _assert_page_renders(built_site, "dashboard", "Studio walkthrough")
    for phrase in [
        "library rail",
        "Perception spectrum",
        "formant dispersion",
        "Metric patch-bays",
        "Measurement warnings",
        "Comparing takes",
    ]:
        assert phrase in html, f"Studio page should cover {phrase!r}."
    # The slug stays `dashboard` for stable bookmarks even though the surface
    # is now called Studio; cross-links resolve to real nav entries.
    for slug in ["home", "practice", "settings", "interpreting-your-first-result"]:
        assert f"/docs/{slug}" in html, f"Studio page should link to /docs/{slug}."


def test_docs_use_one_name_per_concept(built_site: dict[str, str]) -> None:
    """Every page calls the recording surface Studio and the band a target band.

    The page text (tags and link targets stripped, so the stable
    ``/docs/dashboard`` slug is allowed) must not call the surface the
    dashboard or Analyze, or say in zone, in band or in target.
    """
    old_names = re.compile(r"(?i:\bdashboard\b|\bin[ -](?:zone|band|target)\b)|\bAnalyze\b")
    found = {}
    for slug, html in built_site.items():
        text = re.sub(r"<[^>]+>", " ", html)
        hits = sorted({m.group(0) for m in old_names.finditer(text)})
        if hits:
            found[slug] = hits
    assert found == {}
    for slug in ["index", "dashboard", "home", "first-analysis"]:
        assert "Studio" in built_site[slug], slug


def test_home_overview_page(built_site: dict[str, str]) -> None:
    html = built_site["home"]
    _assert_page_renders(built_site, "home", "Home overview")
    for phrase in ["Standing", "Progress chart", "Recordings", "This month"]:
        assert phrase in html, f"Home page should cover {phrase!r}."
    for slug in ["dashboard", "practice", "settings"]:
        assert f"/docs/{slug}" in html, f"Home page should link to /docs/{slug}."


def test_practice_page(built_site: dict[str, str]) -> None:
    html = built_site["practice"]
    _assert_page_renders(built_site, "practice", "Guided practice")
    for phrase in [
        "Feedback fading",
        "Guide",
        "Glance",
        "Blind",
        "Carryover",
        "Listen back first",
        "formant dispersion",
    ]:
        assert phrase in html, f"Practice page should cover {phrase!r}."
    for slug in ["realtime", "settings", "exercises"]:
        assert f"/docs/{slug}" in html, f"Practice page should link to /docs/{slug}."


def test_settings_page(built_site: dict[str, str]) -> None:
    html = built_site["settings"]
    _assert_page_renders(built_site, "settings", "Settings")
    for phrase in ["Gender coding", "Resonance unit", "Whisper", "Targets"]:
        assert phrase in html, f"Settings page should cover {phrase!r}."
    for slug in ["profiles", "configuration", "formants"]:
        assert f"/docs/{slug}" in html, f"Settings page should link to /docs/{slug}."


def test_coherence_reference_page(built_site: dict[str, str]) -> None:
    html = built_site["coherence"]
    _assert_page_renders(built_site, "coherence", "percentile")
    for phrase in ["Matched", "Neutral", "Divergent"]:
        assert phrase in html, f"Coherence page should describe {phrase!r}."
    # Profile dependence must be called out.
    assert "/docs/profiles" in html


def test_speaker_similarity_reference_page(built_site: dict[str, str]) -> None:
    html = built_site["speaker-similarity"]
    _assert_page_renders(built_site, "speaker-similarity", "cosine")
    # Framing must warn this is not speaker verification.
    assert "not speaker verification" in html.lower() or "not verification" in html.lower()
    assert "enroll" in html.lower()


def test_hnr_reference_page(built_site: dict[str, str]) -> None:
    html = built_site["hnr"]
    _assert_page_renders(built_site, "hnr", "Harmonics-to-Noise Ratio")
    # Justify why HNR has no band overlay using Goy et al.
    assert "Goy" in html
    assert "no gender" in html.lower() or "without a gender" in html.lower()


def test_sibilants_reference_page(built_site: dict[str, str]) -> None:
    html = built_site["sibilants"]
    _assert_page_renders(built_site, "sibilants", "heuristic")
    assert "moderate" in html.lower()
    assert "4.5" in html or "4500" in html


def test_intensity_reference_page(built_site: dict[str, str]) -> None:
    html = built_site["intensity"]
    _assert_page_renders(built_site, "intensity", "uncalibrated")
    assert "within" in html.lower()


def test_voice_quality_reference_page(built_site: dict[str, str]) -> None:
    """Ladder order in the page must match the code's preferred_value()."""
    html = built_site["voice-quality"]
    # Ladder rungs in the order preferred_value walks them.
    rungs = ["H1*-A3*", "Corrected H1*-H2*", "Raw H1-H2"]
    positions = [html.find(rung) for rung in rungs]
    for rung, pos in zip(rungs, positions, strict=True):
        assert pos > 0, f"Voice-quality page should mention rung {rung!r}."
    assert positions == sorted(positions), (
        "Voice-quality page ladder must be ordered h1_a3 → "
        "corrected_h1_h2 → raw_h1_h2, matching preferred_value() in "
        "models/results.py."
    )
    # High-F0 suppression threshold is load-bearing and must be stated.
    from vocal_analyzer.engine.voice_quality import HIGH_F0_SUPPRESSION_HZ

    assert f"{HIGH_F0_SUPPRESSION_HZ:.0f}" in html
    for phrase in ["CPPS", "alpha ratio", "Hammarberg", "spectral slope"]:
        assert phrase.lower() in html.lower(), f"Voice-quality page should cover {phrase!r}."


def test_formants_reference_page_matches_band_constants(built_site: dict[str, str]) -> None:
    from vocal_analyzer.models.ranges import FORMANT_DISPERSION_RANGES

    html = built_site["formants"]
    for value in (
        FORMANT_DISPERSION_RANGES.masculine.low,
        FORMANT_DISPERSION_RANGES.masculine.high,
        FORMANT_DISPERSION_RANGES.androgynous.low,
        FORMANT_DISPERSION_RANGES.androgynous.high,
        FORMANT_DISPERSION_RANGES.feminine.low,
        FORMANT_DISPERSION_RANGES.feminine.high,
    ):
        assert f"{value:g}" in html, f"Formants page should render dispersion band value {value!r}."
    for phrase in ["Reby", "Fitch", "Hillenbrand", "Pisanski", "Burg"]:
        assert phrase in html, f"Formants page should reference {phrase!r}."
    # Whole-recording continuity note is load-bearing for the whole docs site.
    assert "benchmark-continuity" in html or "continuity" in html


def test_pitch_reference_page_matches_band_constants(built_site: dict[str, str]) -> None:
    """Rendered pitch bands must equal the PITCH_RANGES constants."""
    from vocal_analyzer.models.ranges import PITCH_RANGES

    html = built_site["pitch"]
    for value in (
        PITCH_RANGES.masculine.low,
        PITCH_RANGES.masculine.high,
        PITCH_RANGES.androgynous.low,
        PITCH_RANGES.androgynous.high,
        PITCH_RANGES.feminine.low,
        PITCH_RANGES.feminine.high,
    ):
        assert f"{value:g}" in html, f"Pitch page should render band value {value!r} verbatim."
    # The page must cite the primary F0-calibration studies and name
    # the adaptive-pitch algorithm explicitly.
    for phrase in ["Leung", "Gelfer", "Davies", "Holmberg", "De Looze", "two-pass"]:
        assert phrase in html, f"Pitch page should reference {phrase!r}."


def test_voice_and_gender_perception_page(built_site: dict[str, str]) -> None:
    html = built_site["voice-and-gender-perception"]
    _assert_page_renders(built_site, "voice-and-gender-perception", "cue hierarchy")
    assert "References" in html
    # Key citations expected in the References section.
    for cite in ["Leung", "Gelfer", "Holmberg", "Davies", "Pisanski"]:
        assert cite in html, f"Expected citation {cite!r} in references."
    # Forward links into reference pages.
    for slug in ["pitch", "formants", "voice-quality", "coherence", "methodology"]:
        assert f"/docs/{slug}" in html, f"Expected forward link to /docs/{slug}"


def test_interpreting_your_first_result_page(built_site: dict[str, str]) -> None:
    html = built_site["interpreting-your-first-result"]
    # Narrative touches every tile the reader sees on the dashboard.
    for phrase in [
        "pitch spectrum bar",
        "formant dispersion",
        "Voice Quality",
        "HNR",
        "Sibilant",
        "Coherence",
        "measurement warning",
        "References",
    ]:
        assert phrase in html, f"Narrative walkthrough missing expected phrase: {phrase!r}"
    # Forward links into reference pages resolve to real pages.
    for slug in ["pitch", "formants", "voice-quality", "hnr", "sibilants", "coherence"]:
        assert f"/docs/{slug}" in html, f"Narrative walkthrough missing forward link: /docs/{slug}"
