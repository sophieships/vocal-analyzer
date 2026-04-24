from __future__ import annotations

from pathlib import Path

from benchmarks.license_matrix import render_license_matrix


def test_license_matrix_is_committed_output() -> None:
    assert Path("benchmarks/CORPUS_LICENSES.md").read_text() == render_license_matrix()
