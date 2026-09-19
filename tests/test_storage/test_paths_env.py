"""Environment overrides for the durable data and config roots (#567)."""

from pathlib import Path

import pytest

from vocal_analyzer.cli.config import get_config_path
from vocal_analyzer.storage import paths
from vocal_analyzer.web.preferences import get_preferences_path


def test_suite_runs_against_an_isolated_data_root() -> None:
    live_root = paths.platform_data_root()
    assert live_root != paths.DEFAULT_DATA_ROOT


def test_data_dir_env_var_overrides_platformdirs(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv(paths.DATA_DIR_ENV_VAR, str(tmp_path))
    assert paths._resolve_data_root() == tmp_path


def test_blank_data_dir_env_var_falls_back_to_platformdirs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(paths.DATA_DIR_ENV_VAR, "  ")
    assert paths._resolve_data_root() == paths.platform_data_root()


def test_config_dir_env_var_moves_config_and_preferences(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv(paths.CONFIG_DIR_ENV_VAR, str(tmp_path))
    assert get_config_path() == tmp_path / "config.toml"
    assert get_preferences_path() == tmp_path / "preferences.json"
