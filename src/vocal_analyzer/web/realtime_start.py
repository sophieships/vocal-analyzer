"""Parsing the ``start`` message of a realtime WebSocket session."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from pydantic import TypeAdapter

from vocal_analyzer.realtime.models import REALTIME_CONFIG_SCHEMA, RealtimeConfig
from vocal_analyzer.web.dto.analysis_settings import AnalysisSettings
from vocal_analyzer.web.dto.take_context import RecordId

_FINAL_ANALYSIS_KEYS: Final[frozenset[str]] = frozenset(
    {
        "profile",
        "goal_profile",
        "pitch_floor",
        "pitch_ceiling",
        "max_formant_hz",
        "preprocess",
        "formant_mode",
        "adaptive_pitch",
        "optimize_formant_ceiling",
        "model",
        "backend",
        "sibilant_method",
        "passage_text",
        "passage_id",
        "alignment_backend",
        "alignment_language",
        "speaker_similarity_method",
        "speaker_reference",
        "setup_fingerprint",
    }
)


def record_id_from_start_message(payload: Mapping[str, Any]) -> str | None:
    """Return the take's ``finalize.record_id``, which must be a RecordId."""
    final = payload.get("finalize")
    record_id = final.get("record_id") if isinstance(final, Mapping) else None
    if record_id is None:
        return None
    return TypeAdapter(RecordId).validate_python(record_id, strict=True)


def take_label(label: object) -> str | None:
    """Return a saved take's label, trimmed and cut to 120 characters, or None when blank."""
    if not isinstance(label, str):
        return None
    return label.strip()[:120] or None


def finalize_intent_from_start_message(
    payload: Mapping[str, Any],
) -> tuple[bool, str | None]:
    """Parse the optional ``finalize`` block of a start message.

    ``{"finalize": {"mode": "hold", "label": "Pitch glide"}}`` asks every
    finalize path to create a held job named for the session. Anything other
    than ``mode: "hold"`` (including the block being absent or malformed)
    keeps the default submit-on-stop behavior.
    """
    raw = payload.get("finalize")
    if not isinstance(raw, Mapping) or raw.get("mode") != "hold":
        return False, None
    return True, take_label(raw.get("label"))


def config_from_start_message(payload: Mapping[str, Any]) -> RealtimeConfig:
    raw_config = payload.get("config")
    if raw_config is None:
        raw_config = {
            key: value
            for key, value in payload.items()
            if key != "type" and key not in _FINAL_ANALYSIS_KEYS
        }
    if not isinstance(raw_config, Mapping):
        raise ValueError("config must be an object")
    config_payload = {
        key: value for key, value in raw_config.items() if key not in _FINAL_ANALYSIS_KEYS
    }
    config_payload.setdefault("schema_version", REALTIME_CONFIG_SCHEMA)
    return RealtimeConfig.from_dict(config_payload)


def settings_from_start_message(payload: Mapping[str, Any]) -> AnalysisSettings:
    raw_config = payload.get("config")
    sources = [payload]
    if isinstance(raw_config, Mapping):
        sources.insert(0, raw_config)
    settings_payload: dict[str, Any] = {}
    for source in sources:
        _copy_if_present(source, settings_payload, "profile", "goal_profile")
        _copy_if_present(source, settings_payload, "goal_profile", "goal_profile")
        _copy_if_present(source, settings_payload, "pitch_floor_hz", "pitch_floor")
        _copy_if_present(source, settings_payload, "pitch_ceiling_hz", "pitch_ceiling")
        for key in (
            "pitch_floor",
            "pitch_ceiling",
            "max_formant_hz",
            "preprocess",
            "formant_mode",
            "adaptive_pitch",
            "optimize_formant_ceiling",
            "model",
            "backend",
            "goal_profile",
            "sibilant_method",
            "passage_text",
            "passage_id",
            "alignment_backend",
            "alignment_language",
            "speaker_similarity_method",
            "speaker_reference",
            "setup_fingerprint",
        ):
            _copy_if_present(source, settings_payload, key, key)
    return AnalysisSettings(**settings_payload)


def _copy_if_present(
    source: Mapping[str, Any],
    destination: dict[str, Any],
    source_key: str,
    destination_key: str,
) -> None:
    if source_key in source:
        destination[destination_key] = source[source_key]
