"""The one-line pointer to `vocal-analyzer config set goal-profile` that analyze
prints while no goal is chosen."""

from __future__ import annotations

import pytest

from tests.test_cli.test_analyze_cmd import (
    _recording_in_cwd,  # noqa: F401  # autouse: the command hashes test.wav
    _redirect_store,
    _stub_analyze_ok,
    runner,
)
from vocal_analyzer.cli import analyze_cmd
from vocal_analyzer.cli.app import app
from vocal_analyzer.config import UserConfig

_GOAL_HINT = "vocal-analyzer config set goal-profile <profile>"


def test_analyze_names_the_config_command_when_no_goal_is_chosen(tmp_path, monkeypatch) -> None:
    _stub_analyze_ok(monkeypatch)
    _redirect_store(tmp_path, monkeypatch)
    monkeypatch.setattr(analyze_cmd, "settle_unchosen_goal_profile", lambda _sessions: UserConfig())

    result = runner.invoke(app, ["analyze", "test.wav"])

    assert result.exit_code == 0
    assert result.output.count(_GOAL_HINT) == 1


@pytest.mark.parametrize(
    ("saved", "args"),
    [
        (UserConfig(goal_profile="masculine_reference", goal_profile_chosen=True), []),
        (UserConfig(), ["--goal-profile", "androgynous_reference"]),
        (UserConfig(), ["--format", "json"]),
    ],
    ids=["chosen", "flag", "json"],
)
def test_analyze_omits_the_goal_hint(tmp_path, monkeypatch, saved, args) -> None:
    _stub_analyze_ok(monkeypatch)
    _redirect_store(tmp_path, monkeypatch)
    monkeypatch.setattr(analyze_cmd, "settle_unchosen_goal_profile", lambda _sessions: saved)

    result = runner.invoke(app, ["analyze", "test.wav", *args])

    assert result.exit_code == 0
    assert "config set goal-profile" not in result.output
