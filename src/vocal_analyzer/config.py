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
import time
import tomllib
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal, cast, get_args

from platformdirs import user_config_dir

from vocal_analyzer.engine.analysis_types import (
    DEFAULT_FORMANT_MODE,
    DEFAULT_SIBILANT_METHOD,
    SavedFormantMode,
    SibilantAnalysisMethod,
)
from vocal_analyzer.engine.constants import (
    DEFAULT_PITCH_CEILING_HZ,
    DEFAULT_PITCH_FLOOR_HZ,
    validate_pitch_bounds,
)
from vocal_analyzer.engine.transcription import (
    DEFAULT_BACKEND,
    DEFAULT_MODEL,
    SUPPORTED_BACKENDS,
    SUPPORTED_MODELS,
    WhisperBackendName,
    WhisperModelName,
)
from vocal_analyzer.models.profiles import UNCHOSEN_PROFILE_KEY, validate_goal_profile_key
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

# How a person who never chose a goal got their profile, decided once by
# ``goal_settlement.settle_unchosen_goal_profile``. ``legacy_default``: they had saved sessions
# from before tracking only became the default, so the old feminine default
# was written for them and Home asks them to confirm it. ``tracking_default``:
# they had none and start on tracking only. Naming a goal clears it.
GoalProfileOrigin = Literal["legacy_default", "tracking_default"]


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
    goal_profile: str = UNCHOSEN_PROFILE_KEY
    # False until the user picks a profile (config.toml has no goal_profile
    # key), so Practice can ask before it shows the default profile's target.
    goal_profile_chosen: bool = False
    goal_set_at: float | None = None
    goal_profile_origin: GoalProfileOrigin | None = None
    # Whether the CLI output and the summary prose name the reference-band
    # classification. On by default, opt-out — turning it off is exactly the
    # existing CUSTOM_TRACKING_ONLY behavior (empty classify_metrics). Web
    # payloads carry the classification data whatever this says.
    show_classification: bool = True
    # Days an errored analysis job survives before the web retention sweep
    # deletes it and its audio. 0 disables the sweep entirely; negative
    # values are rejected. A destructive default, so it only ever touches jobs
    # in the ``error`` status — never held/queued/done.
    errored_job_retention_days: int = DEFAULT_ERRORED_JOB_RETENTION_DAYS
    # Analysis defaults applied to every new analysis from the web app and the
    # CLI. The CLI's per-run options and the jobs API's form fields override
    # them for one analysis.
    pitch_floor: float = DEFAULT_PITCH_FLOOR_HZ
    pitch_ceiling: float = DEFAULT_PITCH_CEILING_HZ
    formant_mode: SavedFormantMode = DEFAULT_FORMANT_MODE
    sibilant_method: SibilantAnalysisMethod = DEFAULT_SIBILANT_METHOD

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
        validate_goal_profile_key(self.goal_profile)
        if self.goal_set_at is not None and not valid_goal_time(self.goal_set_at):
            raise ValueError("Invalid goal timestamp")
        if self.goal_profile_origin is not None and self.goal_profile_origin not in get_args(
            GoalProfileOrigin
        ):
            raise ValueError(f"Unsupported goal_profile_origin {self.goal_profile_origin!r}.")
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
        for name, value in (
            ("pitch_floor", self.pitch_floor),
            ("pitch_ceiling", self.pitch_ceiling),
        ):
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{name} must be a number, got {type(value).__name__}.")
        validate_pitch_bounds(self.pitch_floor, self.pitch_ceiling)
        if self.formant_mode not in get_args(SavedFormantMode):
            raise ValueError(
                f"Unsupported formant_mode {self.formant_mode!r}. "
                f"Choose from: {', '.join(get_args(SavedFormantMode))}"
            )
        if self.sibilant_method not in get_args(SibilantAnalysisMethod):
            raise ValueError(
                f"Unsupported sibilant_method {self.sibilant_method!r}. "
                f"Choose from: {', '.join(get_args(SibilantAnalysisMethod))}"
            )


def valid_goal_time(value: object) -> bool:
    return (
        isinstance(value, int | float) and not isinstance(value, bool) and 0 < value < 253402300800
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
    raw_profile = data.get("goal_profile", UNCHOSEN_PROFILE_KEY)
    raw_show_classification = data.get("show_classification", True)
    raw_retention = data.get("errored_job_retention_days", DEFAULT_ERRORED_JOB_RETENTION_DAYS)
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
            UNCHOSEN_PROFILE_KEY,
        )
        safe_profile = UNCHOSEN_PROFILE_KEY
    goal_profile_chosen = "goal_profile" in data and safe_profile == raw_profile
    goal_profile_origin = data.get("goal_profile_origin")
    if goal_profile_origin is not None and goal_profile_origin not in get_args(GoalProfileOrigin):
        logger.warning(
            "Ignoring invalid goal_profile_origin %r in %s.", goal_profile_origin, config_path
        )
        goal_profile_origin = None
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
    # The pitch bounds are validated as a pair (the floor must stay below the
    # ceiling), so an invalid pair falls back to both defaults.
    safe_pitch_floor = data.get("pitch_floor", DEFAULT_PITCH_FLOOR_HZ)
    safe_pitch_ceiling = data.get("pitch_ceiling", DEFAULT_PITCH_CEILING_HZ)
    try:
        UserConfig(pitch_floor=safe_pitch_floor, pitch_ceiling=safe_pitch_ceiling)
    except ValueError:
        logger.warning(
            "Ignoring invalid pitch_floor/pitch_ceiling %r/%r in %s; falling back to %r/%r.",
            safe_pitch_floor,
            safe_pitch_ceiling,
            config_path,
            DEFAULT_PITCH_FLOOR_HZ,
            DEFAULT_PITCH_CEILING_HZ,
        )
        safe_pitch_floor, safe_pitch_ceiling = DEFAULT_PITCH_FLOOR_HZ, DEFAULT_PITCH_CEILING_HZ
    safe_formant_mode = data.get("formant_mode", DEFAULT_FORMANT_MODE)
    if safe_formant_mode not in get_args(SavedFormantMode):
        logger.warning(
            "Ignoring invalid formant_mode %r in %s; falling back to %r.",
            safe_formant_mode,
            config_path,
            DEFAULT_FORMANT_MODE,
        )
        safe_formant_mode = DEFAULT_FORMANT_MODE
    safe_sibilant_method = data.get("sibilant_method", DEFAULT_SIBILANT_METHOD)
    if safe_sibilant_method not in get_args(SibilantAnalysisMethod):
        logger.warning(
            "Ignoring invalid sibilant_method %r in %s; falling back to %r.",
            safe_sibilant_method,
            config_path,
            DEFAULT_SIBILANT_METHOD,
        )
        safe_sibilant_method = DEFAULT_SIBILANT_METHOD
    return UserConfig(
        whisper_model=safe_model,
        whisper_backend=safe_backend,
        goal_profile=safe_profile,
        goal_set_at=data.get("goal_set_at") if valid_goal_time(data.get("goal_set_at")) else None,
        goal_profile_chosen=goal_profile_chosen,
        goal_profile_origin=goal_profile_origin,
        show_classification=safe_show_classification,
        errored_job_retention_days=safe_retention,
        pitch_floor=float(safe_pitch_floor),
        pitch_ceiling=float(safe_pitch_ceiling),
        formant_mode=safe_formant_mode,
        sibilant_method=safe_sibilant_method,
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
    # Safe because every string field is constrained to identifier-safe ASCII
    # values (Whisper model and analysis-mode literals; profile keys validated
    # against the built-in profiles). If a future field accepts a free-form user string,
    # switch to tomli_w instead of expanding the hand-written escaping.
    body = (
        f'whisper_model = "{config.whisper_model}"\n'
        f'whisper_backend = "{config.whisper_backend}"\n'
        + (f'goal_profile = "{config.goal_profile}"\n' if config.goal_profile_chosen else "")
        + (
            f'goal_profile_origin = "{config.goal_profile_origin}"\n'
            if config.goal_profile_origin
            else ""
        )
        + (f"goal_set_at = {config.goal_set_at}\n" if config.goal_set_at else "")
        + f"show_classification = {str(config.show_classification).lower()}\n"
        f"errored_job_retention_days = {config.errored_job_retention_days}\n"
        f"pitch_floor = {float(config.pitch_floor)!r}\n"
        f"pitch_ceiling = {float(config.pitch_ceiling)!r}\n"
        f'formant_mode = "{config.formant_mode}"\n'
        f'sibilant_method = "{config.sibilant_method}"\n'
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
    pitch_floor: float | None = None,
    pitch_ceiling: float | None = None,
    formant_mode: str | None = None,
    sibilant_method: str | None = None,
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
            new_config = replace(
                new_config,
                goal_profile=goal_profile,
                goal_profile_chosen=True,
                goal_set_at=(
                    current.goal_set_at
                    if current.goal_profile == goal_profile and current.goal_set_at
                    else time.time()
                ),
                goal_profile_origin=None,
            )
        if show_classification is not None:
            new_config = replace(new_config, show_classification=show_classification)
        if errored_job_retention_days is not None:
            new_config = replace(new_config, errored_job_retention_days=errored_job_retention_days)
        # One replace for both bounds: moving the pair past the other saved
        # bound (75/600 -> 650/1000) is valid only once both have changed.
        new_config = replace(
            new_config,
            pitch_floor=new_config.pitch_floor if pitch_floor is None else pitch_floor,
            pitch_ceiling=new_config.pitch_ceiling if pitch_ceiling is None else pitch_ceiling,
        )
        if formant_mode is not None:
            new_config = replace(new_config, formant_mode=cast("SavedFormantMode", formant_mode))
        if sibilant_method is not None:
            new_config = replace(
                new_config, sibilant_method=cast("SibilantAnalysisMethod", sibilant_method)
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
