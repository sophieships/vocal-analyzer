from __future__ import annotations

from benchmarks import reporting


def test_git_metadata_gracefully_handles_non_git_directory(monkeypatch) -> None:
    monkeypatch.setattr(reporting, "_run_git_command", lambda *_args: None)

    metadata = reporting.git_metadata()

    assert metadata == {
        "sha": "<unknown>",
        "short_sha": "nogit",
        "branch": "no-git",
        "dirty": False,
    }


def test_git_metadata_marks_detached_head(monkeypatch) -> None:
    values = {
        ("rev-parse", "HEAD"): "abcdef123456",
        ("rev-parse", "--short", "HEAD"): "abcdef1",
        ("branch", "--show-current"): None,
        ("status", "--short"): "",
    }
    monkeypatch.setattr(reporting, "_run_git_command", lambda *args: values[args])

    metadata = reporting.git_metadata()

    assert metadata["branch"] == "detached-abcdef1"
    assert metadata["dirty"] is False


def test_render_summary_markdown_lists_failures() -> None:
    rendered = reporting.render_summary_markdown(
        {
            "timestamp": "2026-04-01T00:00:00Z",
            "suite": "public",
            "git": {"sha": "abc", "branch": "main", "dirty": False},
            "environment": {
                "machine": "local",
                "python_version": "3.14.0",
                "parselmouth_version": "0.4.7",
            },
        },
        {
            "total_files": 2,
            "passed_files": 1,
            "failed_files": 1,
            "buckets": {"baseline": 1},
            "source_kinds": {"public": 1},
        },
        [{"entry_id": "entry-2", "error_type": "ValueError", "error": "bad audio"}],
    )

    assert "Failed files: 1" in rendered
    assert "`entry-2`" in rendered
