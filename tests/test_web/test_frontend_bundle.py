"""Startup refuses a missing frontend bundle, or one built from other sources."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vocal_analyzer.web import app as app_module
from vocal_analyzer.web import frontend_bundle
from vocal_analyzer.web.app import STATIC_DIR, create_app
from vocal_analyzer.web.frontend_bundle import (
    SOURCES_FILE,
    FrontendBundleError,
    check_frontend_bundle,
    source_checkout_root,
)

CHECKOUT = source_checkout_root()


@pytest.fixture
def copied_build(tmp_path: Path) -> tuple[Path, Path]:
    """A copy of the built bundle's source record and of the sources it lists,
    so a test can edit sources without touching the real checkout."""
    assert CHECKOUT is not None
    bundle = tmp_path / "build"
    bundle.mkdir()
    shutil.copy(STATIC_DIR / "index.html", bundle / "index.html")
    shutil.copy(STATIC_DIR / SOURCES_FILE, bundle / SOURCES_FILE)
    checkout = tmp_path / "checkout"
    for name in json.loads((bundle / SOURCES_FILE).read_text())["files"]:
        target = checkout / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(CHECKOUT / name, target)
    return bundle, checkout


def test_server_startup_fails_without_a_bundle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(app_module, "STATIC_DIR", tmp_path / "build")
    with pytest.raises(FrontendBundleError, match="make web-build"), TestClient(create_app()):
        pass


def test_installed_package_only_needs_the_bundle(copied_build: tuple[Path, Path]) -> None:
    bundle, _ = copied_build
    (bundle / SOURCES_FILE).unlink()
    check_frontend_bundle(bundle, None)
    with pytest.raises(FrontendBundleError, match="Frontend bundle not found"):
        check_frontend_bundle(bundle.parent / "missing", None)


def test_edited_source_file_makes_the_bundle_stale(copied_build: tuple[Path, Path]) -> None:
    bundle, checkout = copied_build
    edited = checkout / "src/vocal_analyzer/web/static/index.html"
    edited.write_text(edited.read_text() + "\n<!-- edited -->\n")
    stale = r"out of date: src/vocal_analyzer/web/static/index\.html changed.*make web-build"
    with pytest.raises(FrontendBundleError, match=stale):
        check_frontend_bundle(bundle, checkout)


def test_edited_stylesheet_source_makes_the_bundle_stale(copied_build: tuple[Path, Path]) -> None:
    """The CSS bundle is compiled from web/ui-src during the build."""
    bundle, checkout = copied_build
    edited = checkout / "web/ui-src/input.css"
    edited.write_text(edited.read_text() + "\n.edited { color: red; }\n")
    with pytest.raises(FrontendBundleError, match=r"out of date: web/ui-src/input\.css changed"):
        check_frontend_bundle(bundle, checkout)


def test_added_and_removed_source_files_make_the_bundle_stale(
    copied_build: tuple[Path, Path],
) -> None:
    bundle, checkout = copied_build
    (checkout / "web/app/added.ts").write_text("export {};\n")
    with pytest.raises(FrontendBundleError, match=r"web/app/added\.ts"):
        check_frontend_bundle(bundle, checkout)
    (checkout / "web/app/added.ts").unlink()
    (checkout / "vite.config.ts").unlink()
    with pytest.raises(FrontendBundleError, match=r"vite\.config\.ts"):
        check_frontend_bundle(bundle, checkout)


def test_bundle_without_a_source_record_is_stale(copied_build: tuple[Path, Path]) -> None:
    bundle, checkout = copied_build
    (bundle / SOURCES_FILE).unlink()
    with pytest.raises(FrontendBundleError, match="make web-build"):
        check_frontend_bundle(bundle, checkout)


def test_hidden_files_do_not_make_the_bundle_stale(copied_build: tuple[Path, Path]) -> None:
    bundle, checkout = copied_build
    (checkout / "web/app/.DS_Store").write_bytes(b"\0")
    check_frontend_bundle(bundle, checkout)


def test_checkout_root_is_the_folder_holding_the_vite_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(frontend_bundle, "CHECKOUT_ROOT", tmp_path)
    assert source_checkout_root() is None
    (tmp_path / "vite.config.ts").write_text("export default {};\n")
    assert source_checkout_root() == tmp_path


def test_server_startup_in_a_checkout_refuses_a_stale_bundle(
    copied_build: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle, checkout = copied_build
    monkeypatch.setattr(app_module, "STATIC_DIR", bundle)
    monkeypatch.setattr(frontend_bundle, "CHECKOUT_ROOT", checkout)
    edited = checkout / "web/app/added.ts"
    edited.write_text("export {};\n")
    with (
        pytest.raises(FrontendBundleError, match=r"out of date: web/app/added\.ts"),
        TestClient(create_app()),
    ):
        pass
