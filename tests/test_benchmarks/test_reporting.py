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
