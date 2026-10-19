"""Tests for the user config module."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from vocal_analyzer.config import (
    UserConfig,
    get_config_path,
    load_config,
    persist_config_update,
    save_config,
    update_goal_profile,
    update_whisper_backend,
)
from vocal_analyzer.engine.transcription import DEFAULT_BACKEND, DEFAULT_MODEL
from vocal_analyzer.goal_settlement import settle_unchosen_goal_profile
from vocal_analyzer.models.profiles import LEGACY_RESULT_PROFILE_KEY


def test_load_config_missing_returns_default(tmp_path: Path) -> None:
    """A missing file should yield the dataclass default without raising."""
    config_path = tmp_path / "config.toml"

    result = load_config(config_path)

    assert result == UserConfig()
    assert result.whisper_model == DEFAULT_MODEL
    assert result.whisper_backend == DEFAULT_BACKEND


def test_save_and_load_roundtrip(tmp_path: Path) -> None:
    """save_config followed by load_config should return the same values."""
    config_path = tmp_path / "nested" / "config.toml"

    save_config(UserConfig(whisper_model="small"), config_path)

    assert config_path.exists()
    assert load_config(config_path).whisper_model == "small"
    assert load_config(config_path).whisper_backend == DEFAULT_BACKEND


def test_save_config_interrupted_leaves_previous_config_readable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A crash mid-save must not corrupt config.toml — the previous value loads.

    save_config now routes through atomic_write_text, so a failure before the
    os.replace leaves the original file intact (the half-written data went only
    to the temp file, which is cleaned up).
    """
    import os

    config_path = tmp_path / "config.toml"
    save_config(UserConfig(whisper_model="small"), config_path)

    def boom_replace(_src: object, _dst: object) -> None:
        raise OSError("simulated crash before rename")

    monkeypatch.setattr(os, "replace", boom_replace)

    with pytest.raises(OSError, match="simulated crash before rename"):
        save_config(UserConfig(whisper_model="medium"), config_path)

    monkeypatch.undo()  # restore os.replace so load_config can read normally
    # The previous config is still parseable and carries the pre-crash value.
    assert load_config(config_path).whisper_model == "small"
    assert not (tmp_path / "config.toml.tmp").exists()


def test_load_config_malformed_file_falls_back(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Malformed TOML should log a warning and return defaults, not raise."""
    config_path = tmp_path / "config.toml"
    config_path.write_text("this is = not valid = toml\n", encoding="utf-8")

    with caplog.at_level(logging.WARNING, logger="vocal_analyzer.config"):
        result = load_config(config_path)

    assert result == UserConfig()
    assert any("Failed to read config file" in rec.message for rec in caplog.records)


def test_load_config_unknown_model_falls_back(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An unrecognized model in the file should warn and fall back to default."""
    config_path = tmp_path / "config.toml"
    config_path.write_text('whisper_model = "huge"\n', encoding="utf-8")

    with caplog.at_level(logging.WARNING, logger="vocal_analyzer.config"):
        result = load_config(config_path)

    assert result.whisper_model == DEFAULT_MODEL
    assert any("Ignoring invalid whisper_model" in rec.message for rec in caplog.records)


def test_load_config_unknown_backend_falls_back(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An unrecognized backend in the file should warn and fall back to default."""
    config_path = tmp_path / "config.toml"
    config_path.write_text('whisper_backend = "gpu-but-spicy"\n', encoding="utf-8")

    with caplog.at_level(logging.WARNING, logger="vocal_analyzer.config"):
        result = load_config(config_path)

    assert result.whisper_backend == DEFAULT_BACKEND
    assert any("Ignoring invalid whisper_backend" in rec.message for rec in caplog.records)


def test_save_config_rejects_unsupported_model(tmp_path: Path) -> None:
    """save_config should refuse to write a value outside SUPPORTED_MODELS."""
    config_path = tmp_path / "config.toml"

    with pytest.raises(ValueError, match="Unsupported whisper_model"):
        save_config(UserConfig(whisper_model="huge"), config_path)

    assert not config_path.exists()


def test_save_config_rejects_unsupported_backend(tmp_path: Path) -> None:
    config_path = tmp_path / "config.toml"

    with pytest.raises(ValueError, match="Unsupported whisper_backend"):
        save_config(UserConfig(whisper_backend="gpu-but-spicy"), config_path)

    assert not config_path.exists()


def test_update_whisper_backend_preserves_file(tmp_path: Path) -> None:
    config_path = tmp_path / "config.toml"
    save_config(UserConfig(whisper_model="tiny"), config_path)

    updated = update_whisper_backend("mlx", config_path)

    assert updated.whisper_model == "tiny"
    assert updated.whisper_backend == "mlx"
    reloaded = load_config(config_path)
    assert reloaded.whisper_model == "tiny"
    assert reloaded.whisper_backend == "mlx"


def test_get_config_path_uses_platformdirs(monkeypatch: pytest.MonkeyPatch) -> None:
    """get_config_path should point inside the platform-appropriate dir."""
    fake_dir = "/tmp/fake-config-dir"
    monkeypatch.delenv("VOCAL_ANALYZER_CONFIG_DIR", raising=False)
    monkeypatch.setattr(
        "vocal_analyzer.config.user_config_dir",
        lambda _app: fake_dir,
    )

    assert get_config_path() == Path(fake_dir) / "config.toml"


def test_load_config_legacy_file_without_goal_profile_uses_default(tmp_path: Path) -> None:
    """Configs written before goal_profile existed must still load cleanly."""
    config_path = tmp_path / "config.toml"
    config_path.write_text('whisper_model = "tiny"\n', encoding="utf-8")
    loaded = load_config(config_path)
    assert loaded.whisper_model == "tiny"
    assert loaded.whisper_backend == DEFAULT_BACKEND
    assert loaded.goal_profile == LEGACY_RESULT_PROFILE_KEY


def test_load_config_unknown_goal_profile_falls_back(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        'whisper_model = "tiny"\ngoal_profile = "bogus"\n',
        encoding="utf-8",
    )

    with caplog.at_level(logging.WARNING, logger="vocal_analyzer.config"):
        loaded = load_config(config_path)

    assert loaded.goal_profile == LEGACY_RESULT_PROFILE_KEY
    assert loaded.whisper_model == "tiny"
    assert any("Ignoring invalid goal_profile" in rec.message for rec in caplog.records)


def test_save_config_rejects_unsupported_goal_profile(tmp_path: Path) -> None:
    config_path = tmp_path / "config.toml"
    with pytest.raises(ValueError, match="Unknown voice goal profile 'bogus'"):
        save_config(UserConfig(goal_profile="bogus"), config_path)
    assert not config_path.exists()


def test_update_goal_profile_persists_value(tmp_path: Path) -> None:
    config_path = tmp_path / "config.toml"
    save_config(UserConfig(whisper_model="tiny"), config_path)

    updated = update_goal_profile("androgynous_reference", config_path)

    assert updated.goal_profile == "androgynous_reference"
    # whisper_model preserved across the update.
    assert updated.whisper_model == "tiny"
    reloaded = load_config(config_path)
    assert reloaded.goal_profile == "androgynous_reference"
    assert reloaded.whisper_model == "tiny"


def test_goal_profile_counts_as_chosen_only_when_config_names_it(tmp_path: Path) -> None:
    config_path = tmp_path / "config.toml"
    assert load_config(config_path).goal_profile_chosen is False

    persist_config_update(show_classification=False, path=config_path)
    assert load_config(config_path).goal_profile_chosen is False

    update_goal_profile(LEGACY_RESULT_PROFILE_KEY, config_path)
    reloaded = load_config(config_path)
    assert reloaded.goal_profile_chosen is True
    assert reloaded.goal_profile == LEGACY_RESULT_PROFILE_KEY


def test_unchosen_user_with_sessions_is_settled_on_the_old_feminine_default(
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "config.toml"

    settle_unchosen_goal_profile(lambda: True, config_path)

    loaded = load_config(config_path)
    assert loaded.goal_profile == "feminine_reference"
    assert loaded.goal_profile_chosen is True
    assert loaded.goal_profile_origin == "legacy_default"


def test_unchosen_user_without_sessions_is_settled_once(tmp_path: Path) -> None:
    """The first upload after settling must not turn a new user into a legacy one."""
    config_path = tmp_path / "config.toml"

    settle_unchosen_goal_profile(lambda: False, config_path)
    settle_unchosen_goal_profile(lambda: True, config_path)

    loaded = load_config(config_path)
    assert loaded.goal_profile_chosen is False
    assert loaded.goal_profile_origin == "tracking_default"
    assert 'goal_profile = "' not in config_path.read_text()


def test_settling_leaves_a_chosen_goal_alone(tmp_path: Path) -> None:
    config_path = tmp_path / "config.toml"
    update_goal_profile("masculine_reference", config_path)

    settle_unchosen_goal_profile(lambda: True, config_path)

    loaded = load_config(config_path)
    assert loaded.goal_profile == "masculine_reference"
    assert loaded.goal_profile_origin is None


def test_choosing_a_goal_clears_the_legacy_default_marker(tmp_path: Path) -> None:
    config_path = tmp_path / "config.toml"
    settle_unchosen_goal_profile(lambda: True, config_path)

    update_goal_profile("feminine_reference", config_path)

    loaded = load_config(config_path)
    assert loaded.goal_profile == "feminine_reference"
    assert loaded.goal_profile_origin is None
    assert "goal_profile_origin" not in config_path.read_text()


def test_invalid_goal_profile_origin_is_ignored(tmp_path: Path) -> None:
    config_path = tmp_path / "config.toml"
    config_path.write_text('goal_profile_origin = "guess"\n')

    assert load_config(config_path).goal_profile_origin is None


def test_hand_written_goal_profile_counts_as_chosen(tmp_path: Path) -> None:
    config_path = tmp_path / "config.toml"
    config_path.write_text('goal_profile = "masculine_reference"\n')

    assert load_config(config_path).goal_profile_chosen is True


def test_load_config_legacy_file_without_show_classification_defaults_true(
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "config.toml"
    config_path.write_text('whisper_model = "small"\n')

    assert load_config(config_path).show_classification is True


def test_load_config_invalid_show_classification_falls_back(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    config_path = tmp_path / "config.toml"
    # A hand-edited non-boolean value must not brick the config.
    config_path.write_text('show_classification = "yes"\n')

    with caplog.at_level(logging.WARNING):
        loaded = load_config(config_path)

    assert loaded.show_classification is True
    assert "show_classification" in caplog.text


def test_save_config_rejects_non_boolean_show_classification(tmp_path: Path) -> None:
    config_path = tmp_path / "config.toml"
    with pytest.raises(ValueError, match="show_classification must be a boolean"):
        save_config(UserConfig(show_classification="yes"), config_path)  # type: ignore[arg-type]


def test_persist_config_update_toggles_show_classification(tmp_path: Path) -> None:
    config_path = tmp_path / "config.toml"
    save_config(
        UserConfig(goal_profile="masculine_reference", goal_profile_chosen=True), config_path
    )

    updated = persist_config_update(show_classification=False, path=config_path)

    # The toggle changes, the unrelated field is preserved.
    assert updated.show_classification is False
    reloaded = load_config(config_path)
    assert reloaded.show_classification is False
    assert reloaded.goal_profile == "masculine_reference"


def test_persist_config_update_moves_both_pitch_bounds_past_the_saved_pair(
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "config.toml"
    save_config(UserConfig(pitch_floor=60.0, pitch_ceiling=150.0), config_path)

    # 200 Hz is above the saved 150 Hz ceiling; it is valid only with the new ceiling.
    persist_config_update(pitch_floor=200, pitch_ceiling=800, path=config_path)

    reloaded = load_config(config_path)
    assert (reloaded.pitch_floor, reloaded.pitch_ceiling) == (200.0, 800.0)


def test_persist_config_update_saves_analysis_modes_and_keeps_other_fields(
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "config.toml"
    save_config(
        UserConfig(goal_profile="masculine_reference", goal_profile_chosen=True), config_path
    )

    persist_config_update(formant_mode="whole", sibilant_method="off", path=config_path)

    reloaded = load_config(config_path)
    assert (reloaded.formant_mode, reloaded.sibilant_method) == ("whole", "off")
    assert reloaded.goal_profile == "masculine_reference"


@pytest.mark.parametrize(
    "update",
    [
        {"pitch_floor": 700.0},
        {"pitch_floor": 300.0, "pitch_ceiling": 200.0},
        {"formant_mode": "diagonal"},
        # Per vowel alone drops the whole-recording formants history compares.
        {"formant_mode": "per_vowel"},
        {"sibilant_method": "ultrasound"},
    ],
)
def test_persist_config_update_rejects_invalid_analysis_defaults(
    tmp_path: Path, update: dict[str, object]
) -> None:
    config_path = tmp_path / "config.toml"

    with pytest.raises(ValueError):
        persist_config_update(path=config_path, **update)  # type: ignore[arg-type]
    assert not config_path.exists()


def test_load_config_invalid_analysis_defaults_fall_back(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        'goal_profile = "masculine_reference"\n'
        "pitch_floor = 500.0\n"
        "pitch_ceiling = 400.0\n"
        'formant_mode = "diagonal"\n'
        'sibilant_method = "word_gated"\n'
    )

    with caplog.at_level(logging.WARNING):
        config = load_config(config_path)

    assert (config.pitch_floor, config.pitch_ceiling) == (
        UserConfig().pitch_floor,
        UserConfig().pitch_ceiling,
    )
    assert config.formant_mode == UserConfig().formant_mode
    # Valid fields next to the invalid ones survive.
    assert config.sibilant_method == "word_gated"
    assert config.goal_profile == "masculine_reference"
    assert "pitch_floor" in caplog.text
    assert "formant_mode" in caplog.text
