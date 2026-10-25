"""Whether analyze's Markdown report carries band labels, following the saved
show_classification setting (GitHub #309)."""

from __future__ import annotations

from tests.test_cli.test_analyze_cmd import (
    _recording_in_cwd,  # noqa: F401  # autouse: the command hashes test.wav
    _redirect_store,
    _stub_analyze_ok,
    runner,
)
from vocal_analyzer.cli import analyze_cmd
from vocal_analyzer.cli.app import app
from vocal_analyzer.config import UserConfig


def _md_metrics_rows(md_text: str) -> list[str]:
    """Return the pipe-delimited data rows of the '## Metrics' table."""
    lines = md_text.splitlines()
    start = lines.index("## Metrics")
    rows: list[str] = []
    for line in lines[start + 1 :]:
        if line.startswith("## "):
            break
        if line.startswith("|") and "----" not in line and "Classification" not in line:
            rows.append(line)
    return rows


def test_analyze_markdown_shows_classification_when_enabled(tmp_path, monkeypatch) -> None:
    """With show_classification on, the Metrics table carries band labels."""
    _stub_analyze_ok(monkeypatch)
    _redirect_store(tmp_path, monkeypatch)
    monkeypatch.setattr(
        analyze_cmd,
        "settle_unchosen_goal_profile",
        lambda _sessions: UserConfig(goal_profile="feminine_reference", show_classification=True),
    )
    out_path = tmp_path / "report.md"

    result = runner.invoke(
        app, ["analyze", "test.wav", "--format", "md", "--output", str(out_path), "--no-save"]
    )

    assert result.exit_code == 0, result.output
    rows = _md_metrics_rows(out_path.read_text(encoding="utf-8"))
    assert rows, "expected classified metric rows when classification is on"
    assert any(band in row for row in rows for band in ("Masculine", "Androgynous", "Feminine"))


def test_analyze_markdown_hides_classification_when_disabled(tmp_path, monkeypatch) -> None:
    """With show_classification off, values remain but band labels are dropped."""
    _stub_analyze_ok(monkeypatch)
    _redirect_store(tmp_path, monkeypatch)
    monkeypatch.setattr(
        analyze_cmd,
        "settle_unchosen_goal_profile",
        lambda _sessions: UserConfig(goal_profile="feminine_reference", show_classification=False),
    )
    out_path = tmp_path / "report.md"

    result = runner.invoke(
        app, ["analyze", "test.wav", "--format", "md", "--output", str(out_path), "--no-save"]
    )

    assert result.exit_code == 0, result.output
    md_text = out_path.read_text(encoding="utf-8")
    # The classified-metrics section is omitted entirely — no dangling header,
    # no classification column. (The Goal line still names the target profile,
    # which is target language, not a classification of the speaker.)
    assert "## Metrics" not in md_text
    assert "Classification" not in md_text
    # Metric values are still reported in the detailed sections.
    assert "170.0 Hz" in md_text
