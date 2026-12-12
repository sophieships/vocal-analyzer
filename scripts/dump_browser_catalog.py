"""Export deterministic catalog/default payloads for the static browser application."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from vocal_analyzer_core import LIVE_RESONANCE_ESTIMATOR, goal_profile_json

# The model and the documentation builder both load this data at import time.
if __name__ == "__main__":
    Path("src/vocal_analyzer/models/goal_profiles.json").write_text(
        goal_profile_json('{"action":"catalog"}') + "\n"
    )

from vocal_analyzer.config import UserConfig
from vocal_analyzer.engine.method_versions import TRANSCRIPTION_METHOD_VERSIONS
from vocal_analyzer.exercises.library import (
    build_exercise_library,
    build_session_plan,
)
from vocal_analyzer.exercises.targets import (
    MAX_PITCH_TARGET_HZ,
    MIN_PITCH_TARGET_HZ,
    ExerciseTargetProfile,
    derive_exercise_target_profile,
)
from vocal_analyzer.models.profiles import VoiceGoalProfile, builtin_goal_profiles
from vocal_analyzer.models.session import SESSION_HEADLINE_KEYS
from vocal_analyzer.summaries.metric_registry import build_evidence_status_catalog
from vocal_analyzer.summaries.presentation import NEAR_MARGINS_ST
from vocal_analyzer.summaries.tooltips import TOOLTIPS
from vocal_analyzer.web.api import config_view_response, get_profiles
from vocal_analyzer.web.docs_registry import METRIC_DOCS, docs_href
from vocal_analyzer.web.dto.exercises import ExerciseLibraryView
from vocal_analyzer.web.preferences import READING_PASSAGE_MAX_LENGTH, Preferences
from vocal_analyzer.web.realtime_sessions import DEFAULT_MAX_SESSION_DURATION_S
from vocal_analyzer.web.ui_catalog import build_ui_catalog


def _exercises(profile: ExerciseTargetProfile, goal: VoiceGoalProfile) -> ExerciseLibraryView:
    exercises = build_exercise_library(profile, goal)
    return ExerciseLibraryView.from_domain(
        profile=profile,
        exercises=exercises,
        session_plan=build_session_plan(profile, exercises, goal),
    )


def browser_catalog() -> dict:
    config = config_view_response(UserConfig()).model_dump(mode="json")
    config["capabilities"] = {
        family: {capability: False for capability in members}
        for family, members in config["capabilities"].items()
    }
    profile = derive_exercise_target_profile([])
    return {
        "schema_version": 1,
        "config": config,
        "catalog": build_ui_catalog(),
        "profiles": asyncio.run(get_profiles()).model_dump(mode="json"),
        "preferences": Preferences().to_dict(),
        "reading_passage_max_length": READING_PASSAGE_MAX_LENGTH,
        # What the installed app's HTTP adapter reports from getCapabilities: its analysis has
        # no length limit and a live session stops after DEFAULT_MAX_SESSION_DURATION_S.
        "installed_limits": {
            "analysis_max_seconds": None,
            "live_max_seconds": DEFAULT_MAX_SESSION_DURATION_S,
        },
        "session_headline_keys": list(SESSION_HEADLINE_KEYS),
        "tooltips": {
            key: TOOLTIPS[key] for key in (*SESSION_HEADLINE_KEYS, "resonance_f1_f3", "vtl_cm")
        },
        "live_resonance_estimator": LIVE_RESONANCE_ESTIMATOR,
        "transcription_method_versions": dict(TRANSCRIPTION_METHOD_VERSIONS),
        "near_margins": dict(NEAR_MARGINS_ST),
        "pitch_anchor_bounds_hz": [MIN_PITCH_TARGET_HZ, MAX_PITCH_TARGET_HZ],
        "docs_links": {key: docs_href(key) for key in METRIC_DOCS},
        "evidence": build_evidence_status_catalog(),
        "exercises": {
            key: _exercises(profile, goal).model_dump(mode="json")
            for key, goal in builtin_goal_profiles().items()
        },
    }


if __name__ == "__main__":
    Path("web/app/application/catalog.json").write_text(
        json.dumps(browser_catalog(), indent=2, sort_keys=True) + "\n"
    )
