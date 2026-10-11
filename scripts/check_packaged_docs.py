"""Smoke-test a running installed artifact with only the standard library."""

import json
import re
import sys
import time
from urllib.error import URLError
from urllib.parse import urljoin
from urllib.request import urlopen


def wait_for_health(base, seconds=60):
    deadline = time.monotonic() + seconds
    while True:
        try:
            with urlopen(base + "/api/v1/health", timeout=2) as response:
                assert response.status == 200, response.status
                return
        except (URLError, ConnectionError, TimeoutError):
            if time.monotonic() >= deadline:
                raise
            time.sleep(1)


def check(base):
    wait_for_health(base)
    with urlopen(base + "/docs/", timeout=5) as response:
        html = response.read().decode()
    with urlopen(base + "/", timeout=5) as response:
        shell = response.read().decode()
    assets = re.findall(r'(?:src|href)="([^"#]+)"', shell)
    assert any(path.endswith(".js") and "/assets/" in path for path in assets)
    assert any(path.endswith(".css") and "/assets/" in path for path in assets)
    with urlopen(base + "/shell-manifest.json", timeout=5) as response:
        inventory = [entry["path"] for entry in json.load(response)["files"]]
    assert any("/mic-capture-worklet-" in path for path in inventory)
    for path in [*assets, *inventory, "/package-service-worker.js"]:
        with urlopen(urljoin(base + "/", path), timeout=5) as response:
            assert response.status == 200, path
    with urlopen(base + "/manifest.json", timeout=5) as response:
        manifest = json.load(response)
    for icon in manifest["icons"]:
        with urlopen(urljoin(base + "/manifest.json", icon["src"]), timeout=5) as response:
            assert response.status == 200, icon["src"]
    assert "docs-content" in html
    assert "make docs" not in html
    with urlopen(base + "/api/v1/docs-links", timeout=5) as response:
        links = json.load(response)
    assert links
    for path in set(links.values()):
        with urlopen(base + path, timeout=5) as response:
            assert response.status == 200, path
            assert "docs-content" in response.read().decode(), path


if __name__ == "__main__":
    check(sys.argv[1])
