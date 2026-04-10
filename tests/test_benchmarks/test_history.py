from __future__ import annotations

import json
from pathlib import Path

import pytest

from benchmarks import history


def test_read_history_skips_malformed_json(monkeypatch, tmp_path: Path) -> None:
    history_file = tmp_path / "history.jsonl"
    history_file.write_text(
        "\n".join(
            [
                json.dumps({"timestamp": "2026-04-01T00:00:00Z", "suite": "public"}),
                "{not-json",
                json.dumps({"timestamp": "2026-04-01T01:00:00Z", "suite": "public"}),
            ]
        )
        + "\n"
    )
    monkeypatch.setattr(history, "HISTORY_FILE", history_file)

    with pytest.warns(UserWarning, match="Skipping malformed history row 2"):
        rows = history.read_history()

    assert [row["timestamp"] for row in rows] == [
        "2026-04-01T00:00:00Z",
        "2026-04-01T01:00:00Z",
    ]


def test_render_history_tolerates_partial_rows(monkeypatch) -> None:
    monkeypatch.setattr(
        history,
        "read_history",
        lambda: [{"timestamp": "2026-04-01T00:00:00Z"}, {"suite": "public"}],
    )

    rendered = history.render_history(limit=10)

    assert "2026-04-01T00:00:00Z" in rendered
    assert "unknown@unknown" in rendered
    assert "<unknown-timestamp>" in rendered


def test_history_main_exits_cleanly_on_error(monkeypatch) -> None:
    monkeypatch.setattr(
        history,
        "_parse_args",
        lambda: type("Args", (), {"limit": 10})(),
    )
    monkeypatch.setattr(
        history,
        "render_history",
        lambda **_kwargs: (_ for _ in ()).throw(ValueError("corrupted history")),
    )

    with pytest.raises(SystemExit, match="corrupted history"):
        history.main()


def test_build_history_record_uses_defaults_for_missing_metadata() -> None:
    record = history.build_history_record(
        mode="run",
        timestamp="2026-04-01T00:00:00Z",
        suite="public",
        baseline_version="v1",
        git={},
        environment={},
        pass_count=1,
        warn_count=2,
        fail_count=3,
        artifact_dir="/tmp/run",
    )

    assert record["branch"] == "unknown"
    assert record["machine"] == "unknown"
    assert record["fail_count"] == 3
