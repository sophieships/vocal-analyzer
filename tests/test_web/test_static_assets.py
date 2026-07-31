"""Static asset coverage for browser-only realtime files."""

from __future__ import annotations

import json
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
    assert image_count > 0

    sizes: list[int] = []
    for index in range(image_count):
        entry_offset = 6 + (16 * index)
        width = data[entry_offset] or 256
        height = data[entry_offset + 1] or 256
        image_size = struct.unpack_from("<I", data, entry_offset + 8)[0]
        image_offset = struct.unpack_from("<I", data, entry_offset + 12)[0]

        # Each directory entry must point at a real, non-empty PNG square.
        assert width == height
        assert data[image_offset : image_offset + 8] == b"\x89PNG\r\n\x1a\n"
        assert image_size > 0
        sizes.append(width)

    # The two ubiquitous browser-tab sizes must be present; the exact set of
    # additional sizes packed into the ICO is an incidental packaging choice.
    assert {16, 32}.issubset(sizes)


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


def test_service_worker_is_served_at_root_scope() -> None:
    """sw.js must serve from the root path so its default scope is the whole app
    ("/") — no Service-Worker-Allowed header needed. It imports the pure logic
    module, and both carry no-cache so a worker/logic update is never trapped
    behind heuristic freshness."""
    with TestClient(create_app()) as client:
        sw = client.get("/sw.js")
        assert sw.status_code == 200
        assert "importScripts(\"sw-logic.js\")" in sw.text
        assert "addEventListener(\"fetch\"" in sw.text
        assert sw.headers.get("cache-control") == "no-cache"

        logic = client.get("/sw-logic.js")
        assert logic.status_code == 200
        assert "vaSwLogic" in logic.text
        assert logic.headers.get("cache-control") == "no-cache"


def test_service_worker_never_caches_dynamic_endpoints() -> None:
    """The worker must leave /api (REST + the SSE streams + the realtime WS
    upgrade) to the network, and only ever cache real same-origin 200s. The
    decision lives in sw-logic.js (node-tested); this pins the wiring so a
    refactor can't silently start caching a dynamic endpoint."""
    logic = (STATIC_DIR / "sw-logic.js").read_text()
    sw = (STATIC_DIR / "sw.js").read_text()

    assert 'parsed.pathname.indexOf("/api/") === 0) return "bypass"' in logic
    assert 'method !== "GET") return "bypass"' in logic
    # sw.js acts on the classification and never handles a bypassed request.
    assert "L.classifyRequest(" in sw
    assert 'if (kind === "bypass") return;' in sw
    # Only cacheable (ok + same-origin) responses are stored.
    assert "isCacheableResponse" in sw


def test_service_worker_assets_are_self_contained() -> None:
    """CSP + the same-origin model forbid external hosts: neither the worker nor
    its logic (nor the offline card) may reference a remote asset."""
    for name in ("sw.js", "sw-logic.js"):
        source = (STATIC_DIR / name).read_text()
        assert "http://" not in source, f"{name} references an external http host"
        assert "https://" not in source, f"{name} references an external https host"


def test_shell_registers_the_service_worker() -> None:
    """The app shell registers the worker, feature-detected and non-fatal. A
    failed registration must warn, never throw."""
    app_js = (STATIC_DIR / "app.js").read_text()

    assert "'serviceWorker' in navigator" in app_js
    assert "navigator.serviceWorker.register('sw.js')" in app_js
    # Non-fatal: registration failure is caught and logged, not thrown.
    register = app_js[app_js.index("navigator.serviceWorker.register('sw.js')") :]
    assert ".catch(" in register[:200]


def test_manifest_is_served_as_static_asset() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/manifest.json")

    assert response.status_code == 200
    manifest = response.json()
    assert manifest["display"] == "standalone"
    assert manifest["start_url"] == "/"


def test_manifest_theme_colors_match_the_shell_meta() -> None:
    """Lockstep by equality, not by two copies of the same literal — a
    rebrand that updates the index meta must not leave the manifest behind."""
    manifest = json.loads((STATIC_DIR / "manifest.json").read_text())
    source = (STATIC_DIR / "index.html").read_text()

    match = re.search(r'<meta name="theme-color" content="(#[0-9A-Fa-f]{6})">', source)
    assert match, "index.html must declare a theme-color meta"
    assert manifest["theme_color"] == match.group(1)
    assert manifest["background_color"] == match.group(1)


def test_manifest_icons_exist_and_match_declared_sizes() -> None:
    manifest = json.loads((STATIC_DIR / "manifest.json").read_text())

    assert manifest["icons"], "the manifest must declare install icons"
    # Launchers that mask icons need at least one maskable-purpose entry.
    assert any(icon.get("purpose") == "maskable" for icon in manifest["icons"])
    for icon in manifest["icons"]:
        data = (STATIC_DIR / icon["src"]).read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n", f"{icon['src']} is not a PNG"
        # IHDR width/height: two big-endian u32s right after the 8-byte
        # signature and 8-byte chunk header.
        width, height = struct.unpack_from(">II", data, 16)
        assert f"{width}x{height}" == icon["sizes"]


def test_static_index_references_manifest() -> None:
    source = (STATIC_DIR / "index.html").read_text()

    assert '<link rel="manifest" href="manifest.json">' in source


def test_static_index_shows_header_logo() -> None:
    source = (STATIC_DIR / "index.html").read_text()

    # The brand mark is the inline waveform glyph stroked with the live amber
    # token — the favicon <img> bakes in a dark rounded background that read
    # as a black box on the light theme's paper.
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


def test_global_loading_bar_uses_theme_aware_tokens() -> None:
    """The bar sits outside the legacy dark-pinned surfaces, so both its rail
    and moving signal must resolve through the active light/dark token set."""
    css = (STATIC_DIR / "app.css").read_text()

    bar = re.search(r"^\.loading-bar\s*\{([^}]*)\}", css, flags=re.MULTILINE)
    signal = re.search(r"^\.loading-bar::after\s*\{([^}]*)\}", css, flags=re.MULTILINE)
    assert bar and "background: var(--line)" in bar.group(1)
    assert signal and "background: var(--amber-fill)" in signal.group(1)


def test_removed_header_tabs_have_no_orphaned_css() -> None:
    css = (STATIC_DIR / "app.css").read_text()
    html = (STATIC_DIR / "index.html").read_text()

    assert ".header-tab" not in css
    assert 'class="header-tab' not in html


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
    assert '<script src="dedup-fetch.js"></script>' in source
    assert '<script src="prefs.js"></script>' in source
    assert '<script src="gender-prefs.js"></script>' in source
    assert '<script src="recordings-format.js"></script>' in source
    assert '<script src="job-events.js"></script>' in source
    assert '<script src="descriptors.js"></script>' in source


def test_shell_assets_exist_on_disk() -> None:
    """Every stylesheet/script the shell references must actually be served, so
    a rename can't ship a 404 the index-string assertions wouldn't catch."""
    for asset in (
        "theme.js",
        "tokens.css",
        "dist/app.css",
        "dedup-fetch.js",
        "prefs.js",
        "gender-prefs.js",
        "recordings-format.js",
        "job-events.js",
        "descriptors.js",
        "home-math.js",
        "home.js",
        "scrub-logic.js",
        "studio-logic.js",
        "studio.js",
        "practice-logic.js",
        "practice.js",
        "settings-logic.js",
        "settings.js",
    ):
        assert (STATIC_DIR / asset).is_file(), f"missing shell asset: {asset}"
    index = (STATIC_DIR / "index.html").read_text()
    assert '<script src="home.js"></script>' in index
    # app.js calls window.vaScrubLogic.seekTimeFromKey unguarded on keydown, so a
    # dropped tag would kill keyboard seeking (and throw) — pin the tag's presence.
    assert '<script src="scrub-logic.js"></script>' in index


# The above-the-fold weights the shell preloads (Archivo body/labels/headings +
# the big Martian Mono numbers on Home and the Practice gauges). These are the
# weights that must paint correct from the first frame under font-display:
# optional — see test_font_faces_avoid_the_swap_reflow.
_PRELOADED_FONTS = (
    "archivo-latin-400-normal.woff2",
    "archivo-latin-600-normal.woff2",
    "archivo-latin-700-normal.woff2",
    "martian-mono-latin-600-normal.woff2",
    "martian-mono-latin-700-normal.woff2",
)


def test_static_index_preloads_critical_fonts() -> None:
    """The shell preloads the prominent above-the-fold font weights so they're
    in hand before the bundle's @font-face is parsed. Without this, optional
    falls back on first paint (the fonts are discovered too late to win the
    block period); with it, text paints in the real font from frame one and
    never reflows. crossorigin is mandatory even same-origin — fonts fetch in
    CORS mode, and a preload missing it downloads a copy the page can't reuse."""
    source = (STATIC_DIR / "index.html").read_text()

    for font in _PRELOADED_FONTS:
        assert (
            f'<link rel="preload" as="font" type="font/woff2" crossorigin href="fonts/{font}">'
        ) in source, f"missing font preload: {font}"


def test_preloaded_fonts_are_served() -> None:
    """A preload pointing at a 404 is worse than none — it costs a request and
    still falls back. Every preloaded weight must exist on disk and serve."""
    with TestClient(create_app()) as client:
        for font in _PRELOADED_FONTS:
            assert (STATIC_DIR / "fonts" / font).is_file(), f"missing font file: {font}"
            response = client.get(f"/fonts/{font}")
            assert response.status_code == 200, font
            assert response.content[:4] == b"wOF2", f"{font} is not a woff2"


def test_font_faces_avoid_the_swap_reflow() -> None:
    """Every @font-face uses font-display: optional, not swap. swap renders
    fallback text first and swaps the web font in once it loads, reflowing
    every metric and heading a beat after paint (the reported "fonts shift
    shortly after load"). optional never swaps. Asserted on both the source
    (input.css) and the served bundle so a rebuild can't regress one."""
    src = Path("web/ui-src/input.css").read_text()
    bundle = (STATIC_DIR / "dist" / "app.css").read_text()

    assert "font-display: swap" not in src
    assert "font-display:swap" not in bundle
    # Every @font-face must opt into `optional`; derive the expected count from
    # the number of @font-face blocks in the file itself, so adding a weight
    # doesn't require touching this test. (Match the declaration with its
    # trailing semicolon so the naming prose in the source comment doesn't
    # inflate the count.)
    src_faces = src.count("@font-face")
    bundle_faces = bundle.count("@font-face")
    assert src_faces > 0 and bundle_faces > 0
    assert src.count("font-display: optional;") == src_faces
    assert bundle.count("font-display:optional") == bundle_faces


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


def _media_block(css: str, query: str) -> str:
    """Return the body of the `@media (<query>)` block, brace-matched."""
    marker = f"@media ({query})"
    assert marker in css, f"no {marker} block in the sheet"
    start = css.index(marker)
    depth = 0
    for index in range(css.index("{", start), len(css)):
        if css[index] == "{":
            depth += 1
        elif css[index] == "}":
            depth -= 1
            if depth == 0:
                return css[start : index + 1]
    raise AssertionError(f"unbalanced braces after @media ({query})")


def _rule_body(block: str, selector: str) -> str:
    """Return the declarations of `selector` inside a media block body."""
    match = re.search(
        r"(?:^|[{;}\n])\s*" + re.escape(selector) + r"\s*\{([^}]*)\}", block
    )
    assert match, f"expected a {selector} rule in {block[:40]}…"
    return match.group(1)


def test_top_rail_compacts_instead_of_scrolling_at_phone_widths() -> None:
    """At 375px the rail's full form (wordmark + three nav links + Customize,
    Settings and the theme toggle) measures ~604px. It used to be poured into
    the `overflow-x: auto` scroller a few rules up, which parked the three
    actions off-screen behind a horizontal scroll nothing signposts — and, on
    any engine that lets that overflow escape, showed up as Home's
    document-level horizontal scrollbar (#463; Home tips over where Settings
    does not because app.js shows Customize on Home alone).

    So the rail must *shrink* below the `sm` breakpoint rather than lean on the
    scroller: no wordmark (the waveform mark keeps the Home link), tighter gaps
    and padding, and an icon-only Customize. Two contracts ride along:

    - the Customize label is visually hidden, never `display: none` — the
      button's accessible name is that label, and it flips to "Done" in edit
      mode, so removing it from the a11y tree would mute the state entirely;
    - once the wordmark folds away the mark is the whole Home link, so the
      anchor's aria-label is the only thing naming it;
    - the phone block adds no wrap and no height of its own, so the rail keeps
      the single 4rem row its `h-16` gives it. Wrapping to a second row would
      fit just as well, but Practice's transport bar docks at `sticky top-16`
      and Studio's player bar at `top: 4rem` — both would land under the
      taller header.
    """
    css = (STATIC_DIR / "app.css").read_text()
    html = (STATIC_DIR / "index.html").read_text()

    # The rules only bite while the markup still carries their hooks.
    assert 'class="va-rail-wordmark' in html, "the rail wordmark lost its hook"
    assert 'class="va-rail-actions' in html, "the rail action cluster lost its hook"
    assert 'id="header-customize-label"' in html, "the Customize label lost its hook"
    assert 'aria-label="Vocal Analyzer — Home"' in html, (
        "the mark is the whole Home link once the wordmark folds away"
    )

    block = _media_block(css, "max-width: 639px")
    # Both blocks match a phone and carry equal specificity, so source order is
    # what makes the compacted gaps win over the 760px block's roomier ones.
    assert css.index("max-width: 760px") < css.index("max-width: 639px"), (
        "the compaction block must follow the 760px block to override it"
    )

    assert "display: none" in _rule_body(block, ".va-rail-wordmark"), (
        "the wordmark must fold away — it is the single widest rail item"
    )

    # Every gap in the row is part of the width budget the fix bought.
    inner = _rule_body(block, ".va-rail-inner")
    assert "gap: 0.75rem" in inner and "padding-left: 1rem" in inner, (
        "the rail must tighten its gaps and side padding at phone widths"
    )
    assert "gap: 0.75rem" in _rule_body(block, ".va-rail nav")
    assert "gap: 0.5rem" in _rule_body(block, ".va-rail-actions")
    assert "padding-left: 0.55rem" in _rule_body(block, "#header-customize-btn"), (
        "Customize must shed its text-sized padding once it is icon-only"
    )

    # Single row: no wrap, no height override (Practice/Studio dock at 4rem).
    assert "flex-wrap" not in inner, "a wrapped rail breaks the top-16 docking"
    assert not re.search(r"(?<![\w-])height\s*:", inner), (
        "the rail must stay the one 4rem row its h-16 gives it"
    )

    label = _rule_body(block, "#header-customize-label")
    assert "display: none" not in label, (
        "hiding the label removes the button's Customize/Done accessible name"
    )
    assert "position: absolute" in label and "clip-path:" in label, (
        "the label must be visually hidden the sr-only way, not removed"
    )


# The measured budget the phone indicator has to live inside. At a 375px
# viewport on a page long enough to carry a document scrollbar (i.e. Home),
# Chromium reports a 49px scrollport for the 64px rail — the 15px classic
# horizontal scrollbar takes the rest — with the active nav link's bottom at
# 36px. A 2px bar hung `B` below the link spans [36 + B - 2, 36 + B], so it
# starts losing pixels once B passes 13 and is gone entirely by 15. 13 is the
# last offset that shows the whole bar.
PHONE_INDICATOR_BUDGET_PX = 13


def _without_comments(css: str) -> str:
    """Drop `/* … */` comments so rule counts don't see prose mentions."""
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def _offset_px(declarations: str, prop: str) -> float:
    """Return `prop`'s length from a rule body, in px (negatives included).

    Accepts the spellings the same fix can wear — `-6px`, `-0.375rem`, and
    unitless `0` — so a units refactor reads as a pass rather than a parse
    failure. The rem conversion is 16 because this sheet pins
    `html { font-size: 16px }` (app.css, top of file) and, being unlayered,
    outranks the bundle's preflight; revisit it if that pin ever moves. The
    property is anchored so `bottom` cannot be matched inside `border-bottom`,
    the way `_rule_body` anchors its selector.
    """
    match = re.search(
        r"(?:^|[{;\n])\s*" + re.escape(prop) + r"\s*:\s*(-?[\d.]+)(px|rem)?\s*(?:;|$)",
        declarations,
    )
    assert match, f"expected a {prop} length in {declarations!r}"
    value = float(match.group(1))
    if match.group(2) == "rem":
        return value * 16
    assert match.group(2) == "px" or value == 0, (
        f"{prop} carries an unsupported unit in {declarations!r}"
    )
    return value


def test_phone_rail_keeps_the_active_route_indicator_visible() -> None:
    """The active-tab underline must stay inside the phone rail's scrollport.

    Below 760px the rail is a scroll container and clips at its scrollport, so
    an indicator hung far enough below the link to reach the rail's edge falls
    outside it (#474). The app.css comment on the rule owns that derivation and
    the measurements behind PHONE_INDICATOR_BUDGET_PX; this test pins four
    things about the fix, not the physics:

    - the base rule still hangs the indicator past the budget, so the override
      has something to correct;
    - the override lives in the same media block as the `overflow-x: auto` that
      causes the clip, rather than drifting away from its reason;
    - exactly two rules style the indicator, in that order — equal specificity
      means any third rule below wins on source order;
    - the override's offset is inside the budget and still below the link.

    Nothing here measures layout — this module reads CSS text — so the budget
    is a recorded Chromium measurement, not a live one. Two further hazards it
    cannot see, both flagged in the app.css comment: the override only governs
    while this unlayered sheet outranks `web/ui-src/input.css`, which still
    compiles the bare base rule into dist/app.css; and if the underline is ever
    *relocated* rather than pulled up (a border, a background, a different
    element), this test should be rewritten around that mechanism, not deleted.
    """
    css = (STATIC_DIR / "app.css").read_text()
    # Comments in this block quote the selector, so every ordering and counting
    # assertion below reads the sheet with them stripped.
    rules = _without_comments(css)

    base = _rule_body(css, ".nav-link.active::after")
    desktop_drop = _offset_px(base, "bottom")
    assert desktop_drop <= -PHONE_INDICATOR_BUDGET_PX, (
        "the base rule must hang the indicator at least as far as the phone "
        "budget, or the override below has nothing left to correct — if the "
        "desktop offset moved inside the budget, re-derive this test rather "
        "than loosening it"
    )

    block = _media_block(css, "max-width: 760px")
    assert "overflow-x: auto" in _rule_body(block, ".va-rail-inner"), (
        "this test pins the indicator against the scroller in THIS block — "
        "if the scroller moved, follow it"
    )
    assert rules.index(".nav-link.active::after") < rules.index("@media (max-width: 760px)"), (
        "the phone override must follow the base rule to win (equal specificity)"
    )
    # A later rule anywhere below wins on source order and reinstates #474 with
    # every assertion above still green, so exactly two may exist. Deliberately
    # over-strict: a third rule that only set `background`, or lived under a
    # desktop `min-width`, would be harmless, but text matching cannot tell
    # those from a phone-matching one — so any third rule fails and asks for a
    # human. `::after` and `:after` are the same selector at the same
    # specificity (the compiled bundle uses the single-colon spelling), so both
    # count.
    assert len(re.findall(r"\.nav-link\.active::?after", rules)) == 2, (
        "only the base rule and the phone override may style the indicator — "
        "a third rule elsewhere in the sheet would silently outrank both"
    )

    phone_drop = _offset_px(_rule_body(block, ".nav-link.active::after"), "bottom")
    assert phone_drop >= -PHONE_INDICATOR_BUDGET_PX, (
        f"the phone indicator hangs {-phone_drop}px below the link, past the "
        f"{PHONE_INDICATOR_BUDGET_PX}px the 375px scrollport leaves it — the "
        "bar starts losing pixels to the same clip that took the desktop one"
    )
    assert phone_drop <= 0, (
        "the indicator must stay at or below the link's box — a positive "
        "offset drags it up across the link's own text"
    )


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


def test_headline_metric_list_has_one_source() -> None:
    """descriptors.js HEADLINE_METRICS is the client's canonical headline
    list; it must mirror the server's _HEADLINE_METRIC_KEYS (what GET
    /sessions serves headlines for), and Home channels / Studio key numbers
    must derive from it rather than hardcoding their own sets (three copies
    used to require coordinated edits or the surfaces disagreed)."""
    import re

    from vocal_analyzer.web.sessions_api import _HEADLINE_METRIC_KEYS

    descriptors = (STATIC_DIR / "descriptors.js").read_text()
    block = descriptors[descriptors.index("HEADLINE_METRICS = [") :]
    block = block[: block.index("];")]
    keys = tuple(re.findall(r'key:\s*"([a-z0-9_]+)"', block))
    assert keys == _HEADLINE_METRIC_KEYS

    assert "D.HEADLINE_METRICS.map" in (STATIC_DIR / "home.js").read_text()
    assert (
        "var KEY_NUMBERS = window.vaDescriptors.HEADLINE_METRICS"
        in (STATIC_DIR / "studio.js").read_text()
    )
