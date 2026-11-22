from __future__ import annotations

from pathlib import Path

import pytest

from scripts import dump_job_edges
from scripts.dump_job_edges import main, render

DOC = """# Lifecycle

Before.

<!-- job-edges:begin -->
stale
<!-- job-edges:end -->

After.
"""


def test_the_diagram_draws_each_initial_status_and_edge() -> None:
    diagram = render()

    assert "    [*] --> held\n" in diagram
    assert "    held --> queued\n" in diagram
    assert "    analyzing --> analyzing\n" in diagram
    assert "    analyzing --> transcribing\n" not in diagram
    assert "    [*] --> transcribing\n" not in diagram


@pytest.mark.parametrize("edit", [None, "    held --> queued\n"])
def test_check_fails_on_a_hand_edit_and_passes_on_the_written_doc(
    tmp_path: Path, monkeypatch, edit: str | None
) -> None:
    doc = tmp_path / "job-lifecycle.md"
    doc.write_text(DOC)
    monkeypatch.setattr(dump_job_edges, "DOC", doc)
    assert main(["--check"]) == 1
    assert main([]) == 0
    written = doc.read_text()
    assert written.startswith("# Lifecycle\n\nBefore.\n\n<!-- job-edges:begin -->\n")
    assert written.endswith("<!-- job-edges:end -->\n\nAfter.\n")
    if edit is not None:
        doc.write_text(written.replace(edit, ""))

    assert main(["--check"]) == (0 if edit is None else 1)


def test_a_doc_without_the_markers_fails(tmp_path: Path, monkeypatch) -> None:
    doc = tmp_path / "job-lifecycle.md"
    doc.write_text("# Lifecycle\n")
    monkeypatch.setattr(dump_job_edges, "DOC", doc)

    assert main([]) == 1
    assert doc.read_text() == "# Lifecycle\n"
