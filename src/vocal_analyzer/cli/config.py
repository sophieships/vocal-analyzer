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
from typing import cast

from platformdirs import user_config_dir

from vocal_analyzer.engine.transcription import (
    DEFAULT_BACKEND,
    DEFAULT_MODEL,
    SUPPORTED_BACKENDS,
    SUPPORTED_MODELS,
    WhisperBackendName,
    WhisperModelName,
)
from vocal_analyzer.models.profiles import DEFAULT_PROFILE_KEY, validate_profile_key
from vocal_analyzer.storage.atomic import atomic_write_text, locked_file
from vocal_analyzer.storage.paths import config_dir_override

logger = logging.getLogger(__name__)

CONFIG_APP_NAME = "vocal-analyzer"
CONFIG_FILENAME = "config.toml"

# Days an errored analysis job (and its audio) is kept before the retention
# sweep reclaims it. A scalar preference, so it lives in config.toml alongside
# goal_profile rather than in preferences.json. 0 disables the sweep (keep
# errored jobs until deleted by hand).
DEFAULT_ERRORED_JOB_RETENTION_DAYS = 14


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
    whisper_backend: WhisperBackendName = DEFAULT_BACKEND
    goal_profile: str = DEFAULT_PROFILE_KEY
    # Whether reference-band classification (the "gender coding" overlay) is
    # shown. On by default, opt-out — turning it off is exactly the existing
    # CUSTOM_TRACKING_ONLY behavior (empty classify_metrics), formalized as a
    # switch the redesign's Settings surface flips. Shared scalar, so it lives
    # in config.toml alongside goal_profile rather than in preferences.json.
    show_classification: bool = True
    # Days an errored analysis job survives before the web retention sweep
    # deletes it and its audio (#342). 0 disables the sweep entirely; negative
    # values are rejected. A destructive default, so it only ever touches jobs
    # in the ``error`` status — never held/queued/done.
    errored_job_retention_days: int = DEFAULT_ERRORED_JOB_RETENTION_DAYS

    def __post_init__(self) -> None:
        if self.whisper_model not in SUPPORTED_MODELS:
            raise ValueError(
                f"Unsupported whisper_model {self.whisper_model!r}. "
                f"Choose from: {', '.join(SUPPORTED_MODELS)}"
            )
        if self.whisper_backend not in SUPPORTED_BACKENDS:
            raise ValueError(
                f"Unsupported whisper_backend {self.whisper_backend!r}. "
                f"Choose from: {', '.join(SUPPORTED_BACKENDS)}"
            )
        validate_profile_key(self.goal_profile)
        if not isinstance(self.show_classification, bool):
            raise ValueError(
                f"show_classification must be a boolean, got "
                f"{type(self.show_classification).__name__}."
            )
        # bool is a subclass of int; reject it so ``True`` can't silently mean
        # "1 day" through a hand-edited or mis-typed config.
        if isinstance(self.errored_job_retention_days, bool) or not isinstance(
            self.errored_job_retention_days, int
        ):
            raise ValueError(
                f"errored_job_retention_days must be an integer, got "
                f"{type(self.errored_job_retention_days).__name__}."
            )
        if self.errored_job_retention_days < 0:
            raise ValueError(
                "errored_job_retention_days must be >= 0 "
                f"(0 disables the sweep), got {self.errored_job_retention_days}."
            )


def get_config_path() -> Path:
    """Return the absolute path to the user config TOML file."""
    override = config_dir_override()
    if override is not None:
        return override / CONFIG_FILENAME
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
    raw_backend = data.get("whisper_backend", DEFAULT_BACKEND)
    raw_profile = data.get("goal_profile", DEFAULT_PROFILE_KEY)
    raw_show_classification = data.get("show_classification", True)
    raw_retention = data.get(
        "errored_job_retention_days", DEFAULT_ERRORED_JOB_RETENTION_DAYS
    )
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
    safe_backend = raw_backend
    try:
        UserConfig(whisper_backend=raw_backend)
    except ValueError:
        logger.warning(
            "Ignoring invalid whisper_backend %r in %s; falling back to %r.",
            raw_backend,
            config_path,
            DEFAULT_BACKEND,
        )
        safe_backend = DEFAULT_BACKEND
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
    safe_show_classification = raw_show_classification
    try:
        UserConfig(show_classification=raw_show_classification)
    except ValueError:
        logger.warning(
            "Ignoring invalid show_classification %r in %s; falling back to True.",
            raw_show_classification,
            config_path,
        )
        safe_show_classification = True
    safe_retention = raw_retention
    try:
        UserConfig(errored_job_retention_days=raw_retention)
    except ValueError:
        logger.warning(
            "Ignoring invalid errored_job_retention_days %r in %s; falling back to %r.",
            raw_retention,
            config_path,
            DEFAULT_ERRORED_JOB_RETENTION_DAYS,
        )
        safe_retention = DEFAULT_ERRORED_JOB_RETENTION_DAYS
    return UserConfig(
        whisper_model=safe_model,
        whisper_backend=safe_backend,
        goal_profile=safe_profile,
        show_classification=safe_show_classification,
        errored_job_retention_days=safe_retention,
    )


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
        f'whisper_backend = "{config.whisper_backend}"\n'
        f'goal_profile = "{config.goal_profile}"\n'
        f"show_classification = {str(config.show_classification).lower()}\n"
        f"errored_job_retention_days = {config.errored_job_retention_days}\n"
    )
    # Crash-safe: a kill or full disk mid-save leaves the previous config.toml
    # readable rather than a truncated, unparsable file.
    atomic_write_text(config_path, body)
    return config_path


def persist_config_update(
    *,
    whisper_model: str | None = None,
    whisper_backend: str | None = None,
    goal_profile: str | None = None,
    show_classification: bool | None = None,
    errored_job_retention_days: int | None = None,
    path: Path | None = None,
) -> UserConfig:
    """Persist a partial config update through the shared validation path."""
    config_path = path or get_config_path()
    with locked_file(config_path):
        current = load_config(config_path)
        # Apply only the provided (non-None) fields, keeping each ``replace``
        # call's keyword typed so the dataclass field types are preserved
        # (a dynamic ``**dict`` spread would erase them to ``str | bool``).
        new_config = current
        if whisper_model is not None:
            # ``UserConfig.__post_init__`` (run by ``replace``) validates the
            # value against SUPPORTED_MODELS, so the cast from the caller's
            # free-form ``str`` to the Literal field type is enforced at runtime.
            new_config = replace(new_config, whisper_model=cast("WhisperModelName", whisper_model))
        if whisper_backend is not None:
            new_config = replace(
                new_config, whisper_backend=cast("WhisperBackendName", whisper_backend)
            )
        if goal_profile is not None:
            new_config = replace(new_config, goal_profile=goal_profile)
        if show_classification is not None:
            new_config = replace(new_config, show_classification=show_classification)
        if errored_job_retention_days is not None:
            new_config = replace(
                new_config, errored_job_retention_days=errored_job_retention_days
            )
        save_config(new_config, config_path)
        return new_config


def update_whisper_model(model: str, path: Path | None = None) -> UserConfig:
    """Update just the whisper model field and persist the result.

    Raises ``ValueError`` via ``UserConfig.__post_init__`` if the model
    name is unsupported — callers (e.g. ``config set``) should catch and
    surface a clear error rather than writing an invalid file.
    """
    return persist_config_update(whisper_model=model, path=path)


def update_whisper_backend(backend: str, path: Path | None = None) -> UserConfig:
    """Update just the whisper backend field and persist the result."""
    return persist_config_update(whisper_backend=backend, path=path)


def update_goal_profile(profile: str, path: Path | None = None) -> UserConfig:
    """Update just the goal profile field and persist the result.

    Raises ``ValueError`` via ``UserConfig.__post_init__`` if the profile
    key is unknown — callers should catch and surface a clear error.
    """
    return persist_config_update(goal_profile=profile, path=path)


def update_show_classification(show: bool, path: Path | None = None) -> UserConfig:
    """Update just the reference-band classification toggle and persist it."""
    return persist_config_update(show_classification=show, path=path)


def update_errored_job_retention_days(days: int, path: Path | None = None) -> UserConfig:
    """Update just the errored-job retention window and persist it.

    Raises ``ValueError`` via ``UserConfig.__post_init__`` if ``days`` is
    negative — callers should catch and surface a clear error.
    """
    return persist_config_update(errored_job_retention_days=days, path=path)
