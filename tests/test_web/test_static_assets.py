"""Serving checks for the shell page and the static assets it references."""

from __future__ import annotations

import re
import struct
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin

from fastapi.testclient import TestClient

from vocal_analyzer.web.app import create_app

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class _ShellRefs(HTMLParser):
    """Collect the `<link>`, `<script>` and `<meta>` tags of a served page."""

    def __init__(self) -> None:
        super().__init__()
        self.links: list[dict[str, str]] = []
        self.scripts: list[str] = []
        self.meta: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name: value or "" for name, value in attrs}
        if tag == "link" and "href" in values:
            self.links.append(values)
        elif tag == "script" and "src" in values:
            self.scripts.append(values["src"])
        elif tag == "meta" and "name" in values:
            self.meta[values["name"]] = values.get("content", "")


def _shell(client: TestClient) -> _ShellRefs:
    response = client.get("/")
    assert response.status_code == 200
    refs = _ShellRefs()
    refs.feed(response.text)
    return refs


def _link(refs: _ShellRefs, rel: str) -> dict[str, str]:
    matches = [link for link in refs.links if rel in link.get("rel", "").split()]
    assert len(matches) == 1, f"expected one <link rel={rel}>, found {matches}"
    return matches[0]


def test_favicon_is_served_as_static_asset() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/favicon.ico")

    assert response.status_code == 200
    assert response.content[:4] == b"\x00\x00\x01\x00"


def test_favicon_contains_common_browser_sizes() -> None:
    with TestClient(create_app()) as client:
        data = client.get("/favicon.ico").content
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
        assert data[image_offset : image_offset + 8] == PNG_SIGNATURE
        assert image_size > 0
        sizes.append(width)

    # The two ubiquitous browser-tab sizes must be present; the exact set of
    # additional sizes packed into the ICO is an incidental packaging choice.
    assert {16, 32}.issubset(sizes)


def test_favicon_svg_is_served_as_static_asset() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/favicon.svg")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/svg+xml")
    assert ET.fromstring(response.content).tag == "{http://www.w3.org/2000/svg}svg"


def test_apple_touch_icon_is_served_as_static_asset() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/apple-touch-icon.png")

    assert response.status_code == 200
    assert response.content[:8] == PNG_SIGNATURE


def test_every_shell_link_and_script_is_served() -> None:
    """Each stylesheet, script, icon, manifest and preload the served shell
    references resolves, with a content type the browser will accept for
    that reference."""
    with TestClient(create_app()) as client:
        refs = _shell(client)
        assert refs.links and refs.scripts
        for link in refs.links:
            response = client.get(link["href"])
            assert response.status_code == 200, link
            content_type = response.headers["content-type"]
            rel = link.get("rel", "").split()
            if "stylesheet" in rel:
                assert content_type.startswith("text/css"), link
            if link.get("type") == "image/svg+xml":
                assert content_type.startswith("image/svg+xml"), link
        for src in refs.scripts:
            response = client.get(src)
            assert response.status_code == 200, src
            assert "javascript" in response.headers["content-type"], src


def test_manifest_start_url_opens_the_shell() -> None:
    with TestClient(create_app()) as client:
        manifest_url = _link(_shell(client), "manifest")["href"]
        manifest = client.get(manifest_url).json()
        start = client.get(urljoin(manifest_url, manifest["start_url"]))

    assert start.status_code == 200
    assert start.headers["content-type"].startswith("text/html")


def test_manifest_theme_colors_match_the_shell_meta() -> None:
    """The installed app's chrome and the browser tab use the same colour."""
    with TestClient(create_app()) as client:
        refs = _shell(client)
        manifest = client.get(_link(refs, "manifest")["href"]).json()

    assert manifest["theme_color"] == refs.meta["theme-color"]
    assert manifest["background_color"] == refs.meta["theme-color"]


def test_manifest_icons_are_served_at_their_declared_sizes() -> None:
    with TestClient(create_app()) as client:
        manifest_url = _link(_shell(client), "manifest")["href"]
        manifest = client.get(manifest_url).json()
        assert manifest["icons"], "the manifest must declare install icons"
        for icon in manifest["icons"]:
            response = client.get(urljoin(manifest_url, icon["src"]))
            assert response.status_code == 200, icon
            assert response.headers["content-type"] == icon["type"], icon
            data = response.content
            assert data[:8] == PNG_SIGNATURE, f"{icon['src']} is not a PNG"
            # IHDR width/height: two big-endian u32s right after the 8-byte
            # signature and 8-byte chunk header.
            width, height = struct.unpack_from(">II", data, 16)
            assert f"{width}x{height}" == icon["sizes"]


def test_preloaded_fonts_are_served_and_used_by_the_stylesheet() -> None:
    """A preload pointing at a 404 costs a request and still falls back, and a
    preload of a URL the stylesheet never requests downloads a font twice.
    Every preloaded font must serve as woff2 at the exact URL a served
    stylesheet's @font-face asks for."""
    with TestClient(create_app()) as client:
        refs = _shell(client)
        fonts = [link["href"] for link in refs.links if link.get("as") == "font"]
        assert fonts
        stylesheets = "".join(
            client.get(link["href"]).text
            for link in refs.links
            if "stylesheet" in link.get("rel", "").split()
        )
        for font in fonts:
            response = client.get(font)
            assert response.status_code == 200, font
            assert response.content[:4] == b"wOF2", f"{font} is not a woff2"
            assert f"url({font})" in stylesheets, f"no served @font-face requests {font}"


def test_static_assets_demand_revalidation() -> None:
    """Shell JS/CSS must carry Cache-Control: no-cache. Without it, browsers
    apply heuristic freshness and keep serving stale bundles across plain
    reloads — shipped fixes looked unshipped until a manual hard refresh.
    ETag/Last-Modified make the forced revalidation a cheap 304."""
    with TestClient(create_app()) as client:
        shell = client.get("/").text
        assets = re.findall(r'(?:src|href)="(/assets/[^"?#]+\.(?:js|css))"', shell)
        assert any(path.endswith(".js") for path in assets)
        assert any(path.endswith(".css") for path in assets)
        for path in ["/", *assets]:
            response = client.get(path)
            assert response.status_code == 200, path
            assert response.headers.get("cache-control") == "no-cache", path
            assert "etag" in response.headers, path


def test_mic_capture_worklet_stays_self_contained() -> None:
    source = Path("web/app/mic-capture-worklet.ts").read_text()

    assert "document" not in source
    assert "window" not in source
    assert "fetch(" not in source
    assert "WebSocket" not in source
    assert "postMessage(" in source
    assert "[packet.buffer]" in source


def test_canvas_surfaces_repaint_on_theme_change() -> None:
    """The timeline canvas can't react to a CSS variable flip on its own:
    theme.js must broadcast the change and timeline.js must re-resolve its
    palette and repaint. If either end of the event drifts, the canvas
    silently keeps the previous theme's colors after a toggle."""
    theme = Path("web/app/theme.ts").read_text()
    timeline = Path("web/app/studio/timeline.ts").read_text()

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

    descriptors = Path("web/app/descriptors.ts").read_text()
    block = descriptors[descriptors.index("HEADLINE_METRICS = [") :]
    block = block[: block.index("];")]
    keys = tuple(re.findall(r'key:\s*"([a-z0-9_]+)"', block))
    assert keys == _HEADLINE_METRIC_KEYS

    assert "D.HEADLINE_METRICS.map" in Path("web/app/home.ts").read_text()
    assert (
        "import {HEADLINE_METRICS as KEY_NUMBERS}"
        in Path("web/app/studio/studio.ts").read_text()
    )
