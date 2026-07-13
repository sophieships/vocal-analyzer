"""Tests for the `vocal-analyzer config show` / `config set` subcommands."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from vocal_analyzer.cli.app import app
from vocal_analyzer.cli.config import UserConfig, load_config, save_config
from vocal_analyzer.engine.transcription import DEFAULT_MODEL

runner = CliRunner()


def _patch_config_path(monkeypatch: pytest.MonkeyPatch, config_path: Path) -> None:
    """Redirect config_cmd's get_config_path to a temp file for the duration of a test."""
    monkeypatch.setattr(
        "vocal_analyzer.cli.config_cmd.get_config_path",
        lambda: config_path,
    )


def test_config_show_reads_persisted_value(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """`vocal-analyzer config show` should print the current whisper model."""
    config_path = tmp_path / "config.toml"
    save_config(UserConfig(whisper_model="small"), config_path)
    _patch_config_path(monkeypatch, config_path)

    result = runner.invoke(app, ["config", "show"])

    assert result.exit_code == 0, result.output
    assert "whisper_model" in result.output
    assert "whisper_backend" in result.output
    assert "small" in result.output


def test_config_show_on_missing_file_shows_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`config show` on a clean machine should report the built-in default."""
    config_path = tmp_path / "config.toml"
    _patch_config_path(monkeypatch, config_path)

    result = runner.invoke(app, ["config", "show"])

    assert result.exit_code == 0, result.output
    assert DEFAULT_MODEL in result.output


def test_config_set_persists_valid_model(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """`config set whisper-model <value>` should write the TOML file."""
    config_path = tmp_path / "config.toml"
    _patch_config_path(monkeypatch, config_path)

    result = runner.invoke(app, ["config", "set", "whisper-model", "small"])

    assert result.exit_code == 0, result.output
    assert load_config(config_path).whisper_model == "small"


def test_config_set_rejects_unsupported_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`config set` should error clearly on an unsupported model."""
    config_path = tmp_path / "config.toml"
    _patch_config_path(monkeypatch, config_path)

    result = runner.invoke(app, ["config", "set", "whisper-model", "huge"])

    assert result.exit_code != 0
    assert "huge" in result.output or "Unsupported" in result.output
    assert not config_path.exists()


def test_config_set_overwrites_existing_value(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Running `config set` twice should leave the latest value in place."""
    config_path = tmp_path / "config.toml"
    _patch_config_path(monkeypatch, config_path)

    first = runner.invoke(app, ["config", "set", "whisper-model", "tiny"])
    second = runner.invoke(app, ["config", "set", "whisper-model", "base"])

    assert first.exit_code == 0, first.output
    assert second.exit_code == 0, second.output
    assert load_config(config_path).whisper_model == "base"


def test_config_set_persists_valid_backend(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config_path = tmp_path / "config.toml"
    _patch_config_path(monkeypatch, config_path)

    result = runner.invoke(app, ["config", "set", "whisper-backend", "mlx"])

    assert result.exit_code == 0, result.output
    assert load_config(config_path).whisper_backend == "mlx"


def test_config_set_rejects_unsupported_backend(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config_path = tmp_path / "config.toml"
    _patch_config_path(monkeypatch, config_path)

    result = runner.invoke(app, ["config", "set", "whisper-backend", "banana"])

    assert result.exit_code != 0
    assert "banana" in result.output or "Unsupported" in result.output
    assert not config_path.exists()


def test_config_show_includes_goal_profile(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config_path = tmp_path / "config.toml"
    save_config(UserConfig(goal_profile="masculine_reference"), config_path)
    _patch_config_path(monkeypatch, config_path)

    result = runner.invoke(app, ["config", "show"])

    assert result.exit_code == 0, result.output
    assert "goal_profile" in result.output
    assert "masculine_reference" in result.output


def test_config_set_goal_profile_persists_value(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config_path = tmp_path / "config.toml"
    _patch_config_path(monkeypatch, config_path)

    result = runner.invoke(app, ["config", "set", "goal-profile", "masculine_reference"])

    assert result.exit_code == 0, result.output
    assert load_config(config_path).goal_profile == "masculine_reference"


def test_config_set_goal_profile_rejects_unknown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config_path = tmp_path / "config.toml"
    _patch_config_path(monkeypatch, config_path)

    result = runner.invoke(app, ["config", "set", "goal-profile", "bogus"])

    assert result.exit_code != 0
    assert "bogus" in result.output or "Unknown" in result.output
    assert not config_path.exists()


def test_config_show_reports_classification_toggle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`config show` should surface the persisted show_classification value."""
    config_path = tmp_path / "config.toml"
    save_config(UserConfig(show_classification=False), config_path)
    _patch_config_path(monkeypatch, config_path)

    result = runner.invoke(app, ["config", "show"])

    assert result.exit_code == 0, result.output
    assert "show_classification" in result.output
    assert "false" in result.output


def test_config_set_show_classification_persists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`config set show-classification false` should write the TOML file."""
    config_path = tmp_path / "config.toml"
    _patch_config_path(monkeypatch, config_path)

    result = runner.invoke(app, ["config", "set", "show-classification", "false"])

    assert result.exit_code == 0, result.output
    assert load_config(config_path).show_classification is False

    result = runner.invoke(app, ["config", "set", "show-classification", "true"])

    assert result.exit_code == 0, result.output
    assert load_config(config_path).show_classification is True


def test_errored_job_retention_days_roundtrips_through_config_file(tmp_path: Path) -> None:
    """The retention scalar survives save → load (#342)."""
    config_path = tmp_path / "config.toml"
    save_config(UserConfig(errored_job_retention_days=30), config_path)

    assert load_config(config_path).errored_job_retention_days == 30
    assert "errored_job_retention_days = 30" in config_path.read_text()


def test_errored_job_retention_days_defaults_to_fourteen() -> None:
    from vocal_analyzer.cli.config import DEFAULT_ERRORED_JOB_RETENTION_DAYS

    assert UserConfig().errored_job_retention_days == 14
    assert DEFAULT_ERRORED_JOB_RETENTION_DAYS == 14


@pytest.mark.parametrize("bad", [-1, True, 1.5, "14"])
def test_errored_job_retention_days_rejects_invalid_values(bad: object) -> None:
    with pytest.raises(ValueError):
        UserConfig(errored_job_retention_days=bad)  # type: ignore[arg-type]


def test_config_load_falls_back_on_invalid_retention_days(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A hand-edited negative retention value logs and falls back to the default,
    rather than bricking config loading."""
    config_path = tmp_path / "config.toml"
    config_path.write_text("errored_job_retention_days = -5\n")

    with caplog.at_level("WARNING"):
        loaded = load_config(config_path)

    assert loaded.errored_job_retention_days == 14
    assert any("errored_job_retention_days" in rec.message for rec in caplog.records)


def test_config_set_errored_job_retention_days_persists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config_path = tmp_path / "config.toml"
    _patch_config_path(monkeypatch, config_path)

    result = runner.invoke(app, ["config", "set", "errored-job-retention-days", "30"])

    assert result.exit_code == 0, result.output
    assert load_config(config_path).errored_job_retention_days == 30


def test_config_set_errored_job_retention_days_rejects_negative(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config_path = tmp_path / "config.toml"
    _patch_config_path(monkeypatch, config_path)

    # `--` stops option parsing so the negative value reaches our validator
    # (rather than typer treating "-1" as an unknown option).
    result = runner.invoke(app, ["config", "set", "errored-job-retention-days", "--", "-1"])

    assert result.exit_code == 1, result.output
    assert not config_path.exists()


def test_config_show_reports_retention_days(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config_path = tmp_path / "config.toml"
    save_config(UserConfig(errored_job_retention_days=21), config_path)
    _patch_config_path(monkeypatch, config_path)

    result = runner.invoke(app, ["config", "show"])

    assert result.exit_code == 0, result.output
    assert "errored_job_retention_days = 21" in result.output
