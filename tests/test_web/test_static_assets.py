"""Serving checks for the shell page and the static assets it references."""

from __future__ import annotations

import json
import re
import struct
import subprocess
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin

import pytest
from fastapi.testclient import TestClient

from vocal_analyzer.web.app import STATIC_DIR, create_app

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
WORKER_URL_HOOKS = Path(__file__).parents[1] / "web_golden" / "worker-url.mjs"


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


def test_unhashed_shell_files_demand_revalidation() -> None:
    """Files whose URL stays the same across builds must carry
    Cache-Control: no-cache. Without it, browsers apply heuristic freshness
    and keep serving a stale shell across plain reloads. ETag/Last-Modified
    make the forced revalidation a 304."""
    with TestClient(create_app()) as client:
        for path in ["/", "/index.html", "/manifest.json", "/package-service-worker.js"]:
            response = client.get(path)
            assert response.status_code == 200, path
            assert response.headers.get("cache-control") == "no-cache", path
            revalidated = client.get(path, headers={"If-None-Match": response.headers["etag"]})
            assert revalidated.status_code == 304, path
            assert revalidated.headers.get("cache-control") == "no-cache", path


def test_content_hashed_assets_are_cached_as_immutable() -> None:
    """The JS/CSS the shell loads have content-hashed names, so a new build
    changes their URLs and browsers may keep each one permanently."""
    with TestClient(create_app()) as client:
        shell = client.get("/").text
        assets = re.findall(r'(?:src|href)="(/assets/[^"?#]+\.(?:js|css))"', shell)
        assert any(path.endswith(".js") for path in assets)
        assert any(path.endswith(".css") for path in assets)
        for path in assets:
            response = client.get(path)
            assert response.status_code == 200, path
            assert (
                response.headers.get("cache-control") == "public, max-age=31536000, immutable"
            ), path


# Runs the served worklet in a fresh V8 context that holds only the
# AudioWorkletGlobalScope names the processor may use. `document`, `window`,
# `fetch` and `WebSocket` do not exist there, so touching any of them throws.
WORKLET_HARNESS = r"""
const assert = require('assert');
const vm = require('vm');
const source = require('fs').readFileSync(0, 'utf8');

const posted = [];
class AudioWorkletProcessor {
  constructor() {
    this.port = {
      onmessage: null,
      postMessage: (message, transfer) => posted.push({ message, transfer }),
    };
  }
}
const registered = {};
vm.runInNewContext(source, {
  sampleRate: 48000,
  AudioWorkletProcessor,
  registerProcessor: (name, processor) => { registered[name] = processor; },
});

const Processor = registered['mic-capture-processor'];
assert.ok(Processor, 'the worklet registers mic-capture-processor');
const node = new Processor({ processorOptions: { packetDurationMs: 1 } });  // 48 frames
const left = new Float32Array(48).fill(0.2);
const right = new Float32Array(48).fill(0.4);
assert.strictEqual(node.process([[left, right]]), true);

assert.strictEqual(posted.length, 1, 'one full packet is posted');
const { message, transfer } = posted[0];
assert.strictEqual(message.type, 'pcm');
assert.strictEqual(message.frameCount, 48);
assert.strictEqual(message.startFrame, 0);
assert.strictEqual(message.sequence, 0);
assert.strictEqual(message.sampleRate, 48000);
assert.ok(
  transfer.length === 1 && transfer[0] === message.buffer,
  'the packet buffer is transferred, not copied',
);
for (const sample of new Float32Array(message.buffer)) {
  assert.ok(Math.abs(sample - 0.3) < 1e-6, 'channels are mixed down to mono');
}

node.process([[new Float32Array(10).fill(0.5)]]);
node.port.onmessage({ data: { type: 'flush' } });
assert.deepStrictEqual(
  posted.slice(1).map(({ message }) => [message.type, message.frameCount ?? message.totalFrames]),
  [['pcm', 10], ['flushed', 58]],
  'flush sends the partial packet, then reports every frame sent',
);
console.log('OK');
"""


@pytest.mark.requires_node
def test_mic_capture_worklet_runs_in_an_audio_worklet_scope(tmp_path: Path) -> None:
    worklets = list((STATIC_DIR / "assets").glob("mic-capture-worklet-*.js"))
    assert len(worklets) == 1, "Build the web UI before running serving checks."
    with TestClient(create_app()) as client:
        response = client.get("/" + worklets[0].relative_to(STATIC_DIR).as_posix())
    assert response.status_code == 200

    harness = tmp_path / "worklet.cjs"
    harness.write_text(WORKLET_HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", str(harness)],
        input=response.text,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"worklet harness failed:\n{result.stdout}\n{result.stderr}"
    assert "OK" in result.stdout


# Toggles the theme through theme.ts and reads the colours a live timeline
# renderer resolved. The stub stylesheet answers per `data-theme`, the way the
# token sheet does in a browser.
THEME_HARNESS = r"""
const assert = require('assert');

const attributes = {};
const TOKENS = { dark: '#0f1117', light: '#f4f1ea' };
global.window = Object.assign(new EventTarget(), {
  location: { origin: 'http://localhost' },
  devicePixelRatio: 1,
  requestAnimationFrame: () => 0,
  getComputedStyle: () => ({
    getPropertyValue: (name) => (name === '--ink' ? TOKENS[attributes['data-theme']] : ''),
  }),
});
global.document = {
  documentElement: {
    setAttribute: (name, value) => { attributes[name] = value; },
    getAttribute: (name) => attributes[name] ?? null,
  },
};

const { theme } = require(process.cwd() + '/web/app/theme.ts');
const { TimelineRenderer } = require(process.cwd() + '/web/app/studio/timeline.ts');
const noop = () => {};
const renderer = new TimelineRenderer({
  getContext: () => new Proxy({}, { get: () => noop }),
  getBoundingClientRect: () => ({ width: 0, height: 0, left: 0, top: 0 }),
  addEventListener: noop,
  style: {},
});
let renders = 0;
renderer.data = {};
renderer.render = () => { renders += 1; };

theme.set('light');
assert.strictEqual(TimelineRenderer.TL.bg, TOKENS.light, 'light toggle re-resolves the palette');
theme.set('dark');
assert.strictEqual(TimelineRenderer.TL.bg, TOKENS.dark, 'dark toggle re-resolves the palette');
assert.strictEqual(renders, 2, 'each toggle repaints the loaded timeline');
console.log('OK');
"""


@pytest.mark.requires_node
def test_timeline_repaints_with_the_new_palette_on_theme_toggle(tmp_path: Path) -> None:
    """A canvas cannot follow a CSS variable flip: toggling the theme must
    re-resolve the timeline's colours and repaint it."""
    harness = tmp_path / "theme.cjs"
    harness.write_text(THEME_HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", "--import", "tsx", "--import", str(WORKER_URL_HOOKS), str(harness)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"theme harness failed:\n{result.stdout}\n{result.stderr}"
    assert "OK" in result.stdout


@pytest.mark.requires_node
def test_client_headline_metrics_match_the_server_headlines() -> None:
    """The client's HEADLINE_METRICS are the metrics GET /sessions serves
    headline values for; a key on one side only renders an empty channel or
    drops a served value."""
    from vocal_analyzer.web.sessions_api import _HEADLINE_METRIC_KEYS

    result = subprocess.run(
        [
            "node",
            "--import",
            "tsx",
            "-e",
            "const {HEADLINE_METRICS} = require(process.cwd() + '/web/app/descriptors.ts');"
            "console.log(JSON.stringify(HEADLINE_METRICS.map((metric) => metric.key)));",
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert tuple(json.loads(result.stdout)) == _HEADLINE_METRIC_KEYS
