"""Smoke-test a running installed artifact with only the standard library."""

import json
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen


def check(base):
    for attempt in range(60):
        try:
            with urlopen(base + "/docs/", timeout=2) as response:
                html = response.read().decode()
            break
        except (URLError, ConnectionError):
            if attempt == 59:
                raise
            time.sleep(1)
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
