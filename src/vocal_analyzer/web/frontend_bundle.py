"""Startup check that the built frontend bundle exists and matches its sources.

``make web-build`` (Vite) writes the bundle to ``web/build`` together with
``build-sources.json``, which lists the build inputs and the SHA-256 of every
file under them at build time. A wheel or Docker image ships the bundle it was
built with and has no frontend sources, so only the presence check applies
there. In a source checkout (editable install, the login service) the server
also re-hashes the inputs and refuses to start when they differ, so a bundle
built before a ``git pull`` or a frontend edit is never served.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

BUNDLE_DIR = Path(__file__).parent / "build"
SOURCES_FILE = "build-sources.json"
# Present only in a source checkout: src/vocal_analyzer/web -> repository root.
CHECKOUT_ROOT = Path(__file__).resolve().parents[3]
_REBUILD_HINT = (
    "Run `make web-build` to build it (run `make web-install` first if node_modules "
    "is missing or package-lock.json changed; both need Node.js 22.12+ and npm)."
)
_LISTED_CHANGES = 5


class FrontendBundleError(RuntimeError):
    """The frontend bundle is missing or was built from other sources."""


def _hash_inputs(root: Path, inputs: list[str]) -> dict[str, str]:
    files: dict[str, str] = {}

    def visit(path: Path) -> None:
        if path.is_dir():
            for entry in path.iterdir():
                if not entry.name.startswith("."):
                    visit(entry)
        elif path.is_file():
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            files[path.relative_to(root).as_posix()] = digest

    for name in inputs:
        visit(root / name)
    return files


def check_frontend_bundle(bundle_dir: Path, checkout_root: Path | None) -> None:
    """Raise ``FrontendBundleError`` if the bundle cannot be served as built.

    ``checkout_root`` is the repository root when the frontend sources are
    present, otherwise ``None`` (installed wheel or Docker image).
    """
    if not (bundle_dir / "index.html").is_file():
        raise FrontendBundleError(
            f"Frontend bundle not found in {bundle_dir}. {_REBUILD_HINT}"
        )
    if checkout_root is None:
        return
    sources_path = bundle_dir / SOURCES_FILE
    if not sources_path.is_file():
        raise FrontendBundleError(
            f"Frontend bundle in {bundle_dir} has no {SOURCES_FILE}, so it predates "
            f"the current build configuration. {_REBUILD_HINT}"
        )
    recorded = json.loads(sources_path.read_text(encoding="utf-8"))
    built: dict[str, str] = recorded["files"]
    current = _hash_inputs(checkout_root, recorded["inputs"])
    changed = sorted(
        name for name in built.keys() | current.keys() if built.get(name) != current.get(name)
    )
    if changed:
        listed = ", ".join(changed[:_LISTED_CHANGES])
        more = len(changed) - _LISTED_CHANGES
        if more > 0:
            listed += f" and {more} more"
        raise FrontendBundleError(
            f"Frontend bundle in {bundle_dir} is out of date: {listed} changed since "
            f"it was built. {_REBUILD_HINT}"
        )


def source_checkout_root() -> Path | None:
    """Return the repository root when running from a source checkout."""
    if (CHECKOUT_ROOT / "vite.config.ts").is_file():
        return CHECKOUT_ROOT
    return None


if __name__ == "__main__":
    # Preflight for scripts/install_service.sh: report the problem before the
    # service manager starts a server that would exit at startup.
    try:
        check_frontend_bundle(BUNDLE_DIR, source_checkout_root())
    except FrontendBundleError as exc:
        sys.exit(str(exc))
