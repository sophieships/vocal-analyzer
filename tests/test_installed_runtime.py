"""The installed runtime's identity in report provenance (ADR 0004)."""

import subprocess
import sys
import types
from pathlib import Path

import pytest

from vocal_analyzer import installed_runtime

REPO = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _fresh_runtime_descriptor():
    installed_runtime.runtime_descriptor.cache_clear()
    yield
    installed_runtime.runtime_descriptor.cache_clear()


def test_editable_checkout_reports_its_git_head():
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True, check=True
    ).stdout.strip()

    assert installed_runtime.runtime_descriptor() == {
        "kind": "installed",
        "package_version": "0.2.0",
        "revision": head,
        "revision_source": "git",
    }


def test_build_stamp_wins_over_the_checkout(monkeypatch):
    stamp = types.ModuleType("vocal_analyzer._build")
    stamp.REVISION = "4f1c0de4f1c0de4f1c0de4f1c0de4f1c0de4f1c0"
    monkeypatch.setitem(sys.modules, "vocal_analyzer._build", stamp)

    descriptor = installed_runtime.runtime_descriptor()

    assert descriptor["revision"] == "4f1c0de4f1c0de4f1c0de4f1c0de4f1c0de4f1c0"
    assert descriptor["revision_source"] == "build"


def test_install_outside_a_checkout_without_a_stamp_has_no_revision(monkeypatch, tmp_path):
    site_packages = tmp_path / "site-packages/vocal_analyzer"
    monkeypatch.setattr(installed_runtime, "_PACKAGE_DIR", site_packages)

    descriptor = installed_runtime.runtime_descriptor()

    assert descriptor["revision"] is None
    assert descriptor["revision_source"] == "none"
