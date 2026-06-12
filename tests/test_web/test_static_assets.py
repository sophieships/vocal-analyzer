"""Static asset coverage for browser-only realtime files."""

from __future__ import annotations

import re
import struct
from pathlib import Path

from fastapi.testclient import TestClient

from vocal_analyzer.web.app import create_app

STATIC_DIR = Path("src/vocal_analyzer/web/static")


def test_mic_capture_worklet_is_served_as_static_asset() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/mic-capture-worklet.js")

    assert response.status_code == 200
    assert "MicCaptureProcessor" in response.text
    assert "registerProcessor('mic-capture-processor'" in response.text


def test_favicon_is_served_as_static_asset() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/favicon.ico")

    assert response.status_code == 200
    assert response.content[:4] == b"\x00\x00\x01\x00"


def test_favicon_contains_common_browser_sizes() -> None:
    data = (STATIC_DIR / "favicon.ico").read_bytes()
    reserved, image_type, image_count = struct.unpack_from("<HHH", data, 0)

    assert (reserved, image_type) == (0, 1)
    assert image_count == 6

    sizes: list[int] = []
    for index in range(image_count):
        entry_offset = 6 + (16 * index)
        width = data[entry_offset] or 256
        height = data[entry_offset + 1] or 256
        bit_count = struct.unpack_from("<H", data, entry_offset + 6)[0]
        image_size = struct.unpack_from("<I", data, entry_offset + 8)[0]
        image_offset = struct.unpack_from("<I", data, entry_offset + 12)[0]

        assert width == height
        assert bit_count == 32
        assert data[image_offset : image_offset + 8] == b"\x89PNG\r\n\x1a\n"
        assert image_size > 0
        sizes.append(width)

    assert sizes == [16, 32, 48, 64, 128, 256]


def test_favicon_svg_is_served_as_static_asset() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/favicon.svg")

    assert response.status_code == 200
    assert "<svg" in response.text
    assert "linearGradient" in response.text


def test_apple_touch_icon_is_served_as_static_asset() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/apple-touch-icon.png")

    assert response.status_code == 200
    assert response.content[:8] == b"\x89PNG\r\n\x1a\n"


def test_static_index_references_icon_family() -> None:
    source = (STATIC_DIR / "index.html").read_text()

    assert '<link rel="icon" href="favicon.svg" type="image/svg+xml">' in source
    assert '<link rel="icon" href="favicon.ico" sizes="any" type="image/x-icon">' in source
    assert '<link rel="apple-touch-icon" href="apple-touch-icon.png">' in source
    assert '<meta name="theme-color" content="#0F1117">' in source


def test_static_index_shows_header_logo() -> None:
    source = (STATIC_DIR / "index.html").read_text()

    # The brand mark is the inline waveform glyph stroked with the live amber
    # token — the favicon <img> bakes in a dark rounded background that read
    # as a black box on the light theme's paper.
    assert 'M2 12c2.2 0 2.2-7 4.4-7s2.2 14 4.4 14 2.2-11 4.4-11 1.6 4 2.4 4H22' in source
    assert 'stroke="var(--amber-ink)"' in source
    assert '<img src="favicon.svg"' not in source
    assert "Vocal&nbsp;Analyzer" in source


def test_static_index_has_primary_nav() -> None:
    """The shell exposes the Home / Studio / Practice surfaces as nav routes.

    The analysis tab is labeled for the place ("Open in Studio" rows land
    there); the #analyze hash stays canonical so bookmarks survive."""
    source = (STATIC_DIR / "index.html").read_text()

    for route in ("home", "analyze", "practice"):
        assert f'data-route="{route}"' in source
    assert 'href="#analyze">Studio</a>' in source
    assert ">Analyze</a>" not in source
    # Benchmarks is dev-only: reachable at #benchmarks by URL, but never
    # linked from the user-facing shell (UX review U7).
    assert 'href="#benchmarks"' not in source


def test_practice_surface_fits_the_viewport_by_design() -> None:
    """The practice surface is a live cockpit: gauges yield to viewport
    height, the trace flexes instead of holding a fixed aspect, no fixed
    hero height forces a scroll, and the footer hides while practicing."""
    css = (STATIC_DIR / "app.css").read_text()
    practice_js = (STATIC_DIR / "practice.js").read_text()

    assert "width: min(360px, 34vh)" in css
    assert "height: clamp(110px, 15vh, 230px)" in css
    assert "body:has(#practice-view:not(.hidden)) > footer" in css
    assert "min-height: 510px" not in css
    # The ring/trace sizes are CSS-owned — inline caps must not creep back.
    assert "max-width:300px" not in practice_js
    assert 'practice-trace", style: "height:auto"' not in practice_js


def test_studio_follows_the_theme_not_a_pinned_dark_palette() -> None:
    """Studio used to re-declare the dark design tokens inside #analyzer-view.
    Once its background went transparent that pin meant near-white text on
    light-mode's cream paper — the whole surface was illegible. Only the
    unmigrated Benchmark view stays pinned; everything Studio renders now
    resolves the live theme tokens."""
    css = (STATIC_DIR / "app.css").read_text()

    # The re-pin block is gone (its marker was the local color-scheme).
    assert "#analyzer-view {\n  color-scheme: dark;" not in css
    assert css.count("--chalk: #ecedf1") == 0  # tokens live in tokens.css only
    # Benchmark keeps the legacy dark pin until it migrates.
    assert "#benchmark-view {\n  background: var(--bg);" in css
    # Light paper has less contrast headroom: the unspoken transcript words
    # need their deeper-ink variants or they vanish into cream at 0.3 opacity.
    assert '[data-theme="light"] .word-measured' in css
    assert '[data-theme="light"] .word-neutral' in css


def test_practice_transport_lives_in_the_sticky_bar() -> None:
    """Start must never land below the fold — a Start you must scroll to is a
    Start that doesn't get pressed. The transport (status · Stop · Start) sits
    inside the sticky practice bar, so no viewport needs a reorder hack (the
    old sub-640px `order: -1` rule is gone)."""
    css = (STATIC_DIR / "app.css").read_text()
    practice_js = (STATIC_DIR / "practice.js").read_text()

    assert "practice-transport" in practice_js
    bar = practice_js[practice_js.index('class: "practice-bar') :]
    bar = bar[: bar.index("main.appendChild")]
    assert "practice-transport" in bar, "the transport cluster must render inside the bar"
    assert "ui.stopBtn" in bar and "ui.startBtn" in bar
    assert ".practice-transport {\n    order: -1;" not in css


def test_static_index_has_settings_affordance() -> None:
    """The top rail exposes a Settings gear routing to the #settings surface."""
    source = (STATIC_DIR / "index.html").read_text()

    assert 'data-route="settings"' in source
    assert 'href="#settings"' in source
    assert '<div id="settings-view" class="hidden"></div>' in source


def test_static_index_loads_design_system_and_stores() -> None:
    """The shell wires the foundation: pre-paint theme, tokens, bundle, prefs."""
    source = (STATIC_DIR / "index.html").read_text()

    assert '<script src="theme.js"></script>' in source
    assert '<link rel="stylesheet" href="tokens.css">' in source
    assert '<link rel="stylesheet" href="dist/app.css">' in source
    assert '<script src="prefs.js"></script>' in source
    assert '<script src="descriptors.js"></script>' in source


def test_shell_assets_exist_on_disk() -> None:
    """Every stylesheet/script the shell references must actually be served, so
    a rename can't ship a 404 the index-string assertions wouldn't catch."""
    for asset in (
        "theme.js",
        "tokens.css",
        "dist/app.css",
        "prefs.js",
        "descriptors.js",
        "home-math.js",
        "home.js",
        "studio-logic.js",
        "studio.js",
        "practice-logic.js",
        "practice.js",
        "settings-logic.js",
        "settings.js",
    ):
        assert (STATIC_DIR / asset).is_file(), f"missing shell asset: {asset}"
    assert '<script src="home.js"></script>' in (STATIC_DIR / "index.html").read_text()


def test_mic_capture_worklet_stays_self_contained() -> None:
    source = (STATIC_DIR / "mic-capture-worklet.js").read_text()

    assert "document" not in source
    assert "window" not in source
    assert "fetch(" not in source
    assert "WebSocket" not in source
    assert "postMessage(" in source
    assert "[packet.buffer]" in source


def test_top_rail_sticks_despite_unlayered_legacy_css() -> None:
    """The rail's `sticky top-0 z-40` utilities live in `@layer utilities`
    (dist/app.css), and the legacy app.css is unlayered and loads last — so any
    `position` it gives `.va-rail` wins regardless of order or specificity. It
    once said `relative`, which un-stuck the header on every surface and left
    Practice's `top-16` bar docking below a strip of raw content. The unlayered
    sheet must therefore say `sticky` itself."""
    source = (STATIC_DIR / "app.css").read_text()

    rail_rules = re.findall(r"^\.va-rail\s*\{([^}]*)\}", source, flags=re.MULTILINE)
    assert rail_rules, "expected a dedicated .va-rail rule in app.css"
    assert any("position: sticky" in body for body in rail_rules)
    # No other unlayered selector group may re-position the rail.
    for body_match in re.finditer(r"([^{}]+)\{([^}]*)\}", source):
        selectors, body = body_match.group(1), body_match.group(2)
        if ".va-rail" in selectors and "position" in body:
            assert "position: sticky" in body


def test_static_assets_demand_revalidation() -> None:
    """Shell JS/CSS must carry Cache-Control: no-cache. Without it, browsers
    apply heuristic freshness and keep serving stale bundles across plain
    reloads — shipped fixes looked unshipped until a manual hard refresh.
    ETag/Last-Modified make the forced revalidation a cheap 304."""
    with TestClient(create_app()) as client:
        for path in ("/", "/app.css", "/practice.js", "/dist/app.css"):
            response = client.get(path)
            assert response.status_code == 200, path
            assert response.headers.get("cache-control") == "no-cache", path
            assert "etag" in response.headers, path


def test_canvas_surfaces_repaint_on_theme_change() -> None:
    """The timeline canvas can't react to a CSS variable flip on its own:
    theme.js must broadcast the change and timeline.js must re-resolve its
    palette and repaint. If either end of the event drifts, the canvas
    silently keeps the previous theme's colors after a toggle."""
    theme = (STATIC_DIR / "theme.js").read_text()
    timeline = (STATIC_DIR / "timeline.js").read_text()

    assert 'new CustomEvent("va-theme-change"' in theme
    assert 'window.addEventListener("va-theme-change"' in timeline
    assert "refreshPalette()" in timeline
