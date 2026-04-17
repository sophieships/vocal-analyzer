"""User configuration for the vocal-analyzer CLI and web UI.

Persists user preferences (currently just the preferred Whisper model) to a
small TOML file under the platform-appropriate config directory so that
repeated CLI invocations and the web dashboard can share a default without
requiring ``--model`` on every run.

The file lives at ``{user_config_dir}/vocal-analyzer/config.toml``. It is
created on first ``save_config`` call; ``load_config`` tolerates a missing
or malformed file by returning defaults and logging a warning.
"""

from __future__ import annotations

import logging
import tomllib
from dataclasses import dataclass, replace
from pathlib import Path

from platformdirs import user_config_dir

from vocal_analyzer.engine.transcription import (
    DEFAULT_MODEL,
    SUPPORTED_MODELS,
    WhisperModelName,
)
from vocal_analyzer.models.profiles import BUILTIN_PROFILES, DEFAULT_PROFILE_KEY

logger = logging.getLogger(__name__)

CONFIG_APP_NAME = "vocal-analyzer"
CONFIG_FILENAME = "config.toml"


@dataclass(frozen=True)
class UserConfig:
    """User-facing preferences that persist across invocations.

    Validation lives in ``__post_init__`` so **every** construction path —
    direct instantiation, ``replace()``, ``load_config``, ``save_config`` —
    is guarded by the same check. Without this, a future field author who
    forgets to update ``save_config``'s validation (or a caller that
    bypasses save entirely) could land an invalid value in memory and
    surface it to faster-whisper as a raw string.
    """

    whisper_model: WhisperModelName = DEFAULT_MODEL
    goal_profile: str = DEFAULT_PROFILE_KEY

    def __post_init__(self) -> None:
        if self.whisper_model not in SUPPORTED_MODELS:
            raise ValueError(
                f"Unsupported whisper_model {self.whisper_model!r}. "
                f"Choose from: {', '.join(SUPPORTED_MODELS)}"
            )
        if self.goal_profile not in BUILTIN_PROFILES:
            valid = ", ".join(sorted(BUILTIN_PROFILES))
            raise ValueError(
                f"Unsupported goal_profile {self.goal_profile!r}. "
                f"Choose from: {valid}"
            )


def get_config_path() -> Path:
    """Return the absolute path to the user config TOML file."""
    return Path(user_config_dir(CONFIG_APP_NAME)) / CONFIG_FILENAME


def load_config(path: Path | None = None) -> UserConfig:
    """Load the user config, returning defaults on missing or malformed files."""
    config_path = path or get_config_path()
    if not config_path.exists():
        return UserConfig()

    try:
        with config_path.open("rb") as handle:
            data = tomllib.load(handle)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        logger.warning(
            "Failed to read config file %s (%s); using defaults.",
            config_path,
            exc,
        )
        return UserConfig()

    raw_model = data.get("whisper_model", DEFAULT_MODEL)
    raw_profile = data.get("goal_profile", DEFAULT_PROFILE_KEY)
    # Construction raises ValueError via __post_init__ on an invalid value.
    # Catch per-field so a hand-edited config file can't brick the CLI —
    # log the bad value(s) and fall back to defaults for any field that
    # fails validation. Validate the model first so we can isolate which
    # field was bad.
    safe_model = raw_model
    try:
        UserConfig(whisper_model=raw_model)
    except ValueError:
        logger.warning(
            "Ignoring invalid whisper_model %r in %s; falling back to %r.",
            raw_model,
            config_path,
            DEFAULT_MODEL,
        )
        safe_model = DEFAULT_MODEL
    safe_profile = raw_profile
    try:
        UserConfig(goal_profile=raw_profile)
    except ValueError:
        logger.warning(
            "Ignoring invalid goal_profile %r in %s; falling back to %r.",
            raw_profile,
            config_path,
            DEFAULT_PROFILE_KEY,
        )
        safe_profile = DEFAULT_PROFILE_KEY
    return UserConfig(whisper_model=safe_model, goal_profile=safe_profile)


def save_config(config: UserConfig, path: Path | None = None) -> Path:
    """Persist the config to disk, creating parent directories as needed.

    ``UserConfig.__post_init__`` guarantees ``config.whisper_model`` is
    valid — this function trusts its argument.
    """
    config_path = path or get_config_path()
    config_path.parent.mkdir(parents=True, exist_ok=True)

    # Hand-write the TOML: this file holds a small set of scalar strings, so
    # pulling in a writer dependency (tomli_w) would be disproportionate.
    # Safe because both fields are constrained to identifier-safe ASCII
    # values (Whisper model literals; profile keys validated against
    # BUILTIN_PROFILES). If a future field accepts a free-form user string,
    # switch to tomli_w instead of expanding the hand-written escaping.
    body = (
        f'whisper_model = "{config.whisper_model}"\n'
        f'goal_profile = "{config.goal_profile}"\n'
    )
    config_path.write_text(body, encoding="utf-8")
    return config_path


def update_whisper_model(model: str, path: Path | None = None) -> UserConfig:
    """Update just the whisper model field and persist the result.

    Raises ``ValueError`` via ``UserConfig.__post_init__`` if the model
    name is unsupported — callers (e.g. ``config set``) should catch and
    surface a clear error rather than writing an invalid file.
    """
    current = load_config(path)
    new_config = replace(current, whisper_model=model)  # type: ignore[arg-type]
    save_config(new_config, path)
    return new_config


def update_goal_profile(profile: str, path: Path | None = None) -> UserConfig:
    """Update just the goal profile field and persist the result.

    Raises ``ValueError`` via ``UserConfig.__post_init__`` if the profile
    key is unknown — callers should catch and surface a clear error.
    """
    current = load_config(path)
    new_config = replace(current, goal_profile=profile)
    save_config(new_config, path)
    return new_config
