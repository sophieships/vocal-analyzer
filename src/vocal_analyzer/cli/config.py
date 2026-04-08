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

from vocal_analyzer.engine.transcription import DEFAULT_MODEL, SUPPORTED_MODELS

logger = logging.getLogger(__name__)

CONFIG_APP_NAME = "vocal-analyzer"
CONFIG_FILENAME = "config.toml"


@dataclass(frozen=True)
class UserConfig:
    """User-facing preferences that persist across invocations."""

    whisper_model: str = DEFAULT_MODEL


def get_config_path() -> Path:
    """Return the absolute path to the user config TOML file."""
    return Path(user_config_dir(CONFIG_APP_NAME)) / CONFIG_FILENAME


def _validate_whisper_model(value: object, *, source: str) -> str:
    """Return a valid whisper model name, falling back to the default on error."""
    if not isinstance(value, str) or value not in SUPPORTED_MODELS:
        logger.warning(
            "Ignoring invalid whisper_model %r in %s; falling back to %r.",
            value,
            source,
            DEFAULT_MODEL,
        )
        return DEFAULT_MODEL
    return value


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
    whisper_model = _validate_whisper_model(raw_model, source=str(config_path))
    return UserConfig(whisper_model=whisper_model)


def save_config(config: UserConfig, path: Path | None = None) -> Path:
    """Persist the config to disk, creating parent directories as needed.

    Raises ``ValueError`` if the config holds an unsupported whisper model so
    callers (e.g. ``config set``) can surface a clear error instead of writing
    an invalid file.
    """
    if config.whisper_model not in SUPPORTED_MODELS:
        raise ValueError(
            f"Unsupported whisper_model {config.whisper_model!r}. "
            f"Choose from: {', '.join(SUPPORTED_MODELS)}"
        )

    config_path = path or get_config_path()
    config_path.parent.mkdir(parents=True, exist_ok=True)

    # Hand-write the TOML: this file holds a single scalar string, so pulling
    # in a writer dependency (tomli_w) would be disproportionate.
    body = f'whisper_model = "{config.whisper_model}"\n'
    config_path.write_text(body, encoding="utf-8")
    return config_path


def update_whisper_model(model: str, path: Path | None = None) -> UserConfig:
    """Update just the whisper model field and persist the result."""
    current = load_config(path)
    new_config = replace(current, whisper_model=model)
    save_config(new_config, path)
    return new_config
