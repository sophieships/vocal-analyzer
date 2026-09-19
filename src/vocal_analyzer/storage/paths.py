"""Canonical platform paths for durable vocal-analyzer user data."""

import os
from pathlib import Path
from typing import Final

from platformdirs import user_data_dir

DATA_APP_NAME: Final = "vocal-analyzer"

# Whole-process overrides, so test gates, agents and tooling can keep a run
# away from the owner's real sessions without patching each store.
DATA_DIR_ENV_VAR: Final = "VOCAL_ANALYZER_DATA_DIR"
CONFIG_DIR_ENV_VAR: Final = "VOCAL_ANALYZER_CONFIG_DIR"


def platform_data_root() -> Path:
    """Return the platformdirs data root, ignoring any environment override."""
    return Path(user_data_dir(DATA_APP_NAME))


def _resolve_data_root() -> Path:
    override = os.environ.get(DATA_DIR_ENV_VAR, "").strip()
    if override:
        return Path(override).expanduser()
    return platform_data_root()


def config_dir_override() -> Path | None:
    """Return the ``VOCAL_ANALYZER_CONFIG_DIR`` override, or None when unset.

    ``config.toml`` and ``preferences.json`` fall back to their own
    ``platformdirs.user_config_dir`` lookup when this returns None.
    """
    override = os.environ.get(CONFIG_DIR_ENV_VAR, "").strip()
    return Path(override).expanduser() if override else None


# Resolve once so every durable store in this process agrees on the same root.
# Individual stores keep accepting explicit paths/roots for tests and tooling.
DEFAULT_DATA_ROOT: Final = _resolve_data_root()
