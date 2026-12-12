"""Tests for scripts/check_doc_style.py."""

from __future__ import annotations

from pathlib import Path

from scripts import check_doc_style


def test_check_text_flags_slop_vague_and_british_spelling() -> None:
    text = (
        "# Guide\n\nWe leveraged a seamless approach under the hood, and/or checked the colour.\n"
    )
    faults = check_doc_style.check_text("docs/example.md", text)
    messages = [msg for _, msg in faults]
    assert any("leveraged" in m for m in messages)
    assert any("seamless" in m for m in messages)
    assert any("under the hood" in m for m in messages)
    assert any("and/or" in m for m in messages)
    assert any("colour" in m for m in messages)


def test_check_text_ignores_code_spans_and_fences() -> None:
    text = (
        "# Guide\n\n"
        "Use `colour` and `leveraged` in code.\n\n"
        "```python\n"
        "# under the hood seamless behaviour\n"
        "```\n"
    )
    assert check_doc_style.check_text("docs/example.md", text) == []


def test_check_text_enforces_adr_sections() -> None:
    valid = (
        "# ADR-0099: One rule\n\n"
        "## Problem\nText.\n\n"
        "## Decision\nText.\n\n"
        "## Rejected options\nText.\n\n"
        "## Verification\nText.\n\n"
        "## Revisit trigger\nText.\n"
    )
    assert check_doc_style.check_text("docs/adr/0099-example.md", valid) == []

    invalid = "# Wrong title\n\n## Problem\nText.\n"
    faults = check_doc_style.check_text("docs/adr/0099-example.md", invalid)
    assert len(faults) == 2


def test_link_faults_detect_broken_files_and_anchors(tmp_path: Path) -> None:
    target = tmp_path / "target.md"
    target.write_text("# Target\n\n## Good heading\n\nBody.\n", encoding="utf-8")
    source = tmp_path / "index.md"
    source.write_text(
        "# Index\n\n"
        "[ok](target.md#good-heading)\n"
        "[bad anchor](target.md#missing-heading)\n"
        "[bad file](missing.md)\n"
        "[external](https://example.com)\n"
        "[user docs](/docs/pitch#median-f0)\n",
        encoding="utf-8",
    )
    errors = check_doc_style.check_repo(tmp_path, [str(source)])
    assert len(errors) == 2
    assert any("broken heading anchor" in e for e in errors)
    assert any("broken relative link" in e for e in errors)


def test_repo_docs_pass_doc_style_check() -> None:
    assert check_doc_style.check_repo(check_doc_style.REPO_ROOT) == []
