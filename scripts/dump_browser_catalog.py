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
from vocal_analyzer.engine.alignment import build_alignment_data
from vocal_analyzer.engine.method_versions import (
    TRANSCRIPT_EDIT_METHOD_VERSION,
    TRANSCRIPTION_METHOD_VERSIONS,
    analysis_method_versions,
)
from vocal_analyzer.engine.vowel_labels import VOWEL_CLASSES
from vocal_analyzer.exercises.targets import (
    MAX_PITCH_TARGET_HZ,
    MIN_PITCH_TARGET_HZ,
)
from vocal_analyzer.models.profiles import FEMININE_REFERENCE
from vocal_analyzer.models.session import SESSION_HEADLINE_KEYS
from vocal_analyzer.models.transcription import TranscriptResult, TranscriptSegment
from vocal_analyzer.summaries.display_core import DISPLAY_FIELDS, display_catalog
from vocal_analyzer.summaries.evidence_tiers import DISPLAY_METRIC_PATHS
from vocal_analyzer.summaries.metric_registry import build_evidence_status_catalog
from vocal_analyzer.summaries.presentation import (
    BAND_EDGE_TOLERANCES,
    FRONTEND_RANGES,
    NEAR_MARGINS_ST,
    serialize_range,
)
from vocal_analyzer.summaries.short_labels import SHORT_LABELS
from vocal_analyzer.summaries.tooltips import TOOLTIPS
from vocal_analyzer.visualizations.vowel_charts import (
    VOWEL_DOT_COLORS,
    render_vowel_bars_svg,
    render_vowel_space_svg,
)
from vocal_analyzer.web.api import config_view_response, get_profiles
from vocal_analyzer.web.docs_registry import METRIC_DOCS, docs_href
from vocal_analyzer.web.preferences import READING_PASSAGE_MAX_LENGTH, Preferences
from vocal_analyzer.web.realtime_sessions import DEFAULT_MAX_SESSION_DURATION_S
from vocal_analyzer.web.ui_catalog import build_ui_catalog


def browser_catalog() -> dict:
    edited = TranscriptResult("word", [TranscriptSegment("word", 0, 1)], "edited", [])
    config = config_view_response(UserConfig()).model_dump(mode="json")
    config["capabilities"] = {
        family: {capability: False for capability in members}
        for family, members in config["capabilities"].items()
    }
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
        "tooltips": TOOLTIPS,
        "short_labels": SHORT_LABELS,
        "display_fields": {k: v.split() for k, v in DISPLAY_FIELDS.items()},
        "display": display_catalog(FEMININE_REFERENCE),
        "saved": {
            "alignment": [
                {
                    **build_alignment_data(transcript=t, requested_backend=b).to_dict(),
                    "word_segments": [],
                }
                for t, b in ((None, None), (edited, "transcript"), (edited, "ctc_wav2vec2"))
            ],
            "versions": [
                analysis_method_versions(ceiling_search=search, per_vowel_only=per)
                for search in (False, True)
                for per in (False, True)
            ],
            "edit": TRANSCRIPT_EDIT_METHOD_VERSION,
            "ranges": {name: serialize_range(r) for name, r in FRONTEND_RANGES.items()},
            "vowels": [
                dict(v, name=k, color=VOWEL_DOT_COLORS[k]) for k, v in VOWEL_CLASSES.items()
            ],
            "space": render_vowel_space_svg(None),
            "bars": render_vowel_bars_svg(None),
        },
        "headline_paths": {key: DISPLAY_METRIC_PATHS[key][0] for key in SESSION_HEADLINE_KEYS},
        "band_edge_tolerances": BAND_EDGE_TOLERANCES,
        "live_resonance_estimator": LIVE_RESONANCE_ESTIMATOR,
        "transcription_method_versions": dict(TRANSCRIPTION_METHOD_VERSIONS),
        "near_margins": dict(NEAR_MARGINS_ST),
        "pitch_anchor_bounds_hz": [MIN_PITCH_TARGET_HZ, MAX_PITCH_TARGET_HZ],
        "docs_links": {key: docs_href(key) for key in METRIC_DOCS},
        "evidence": build_evidence_status_catalog(),
    }


if __name__ == "__main__":
    Path("web/app/application/catalog.json").write_text(
        json.dumps(browser_catalog(), indent=2, sort_keys=True) + "\n"
    )
