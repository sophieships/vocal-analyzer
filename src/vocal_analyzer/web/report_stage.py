"""The installed worker's report stage: profile resolution and one pipeline run."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import parselmouth

from vocal_analyzer.engine.analyzer import AnalysisConfig
from vocal_analyzer.models.profiles import get_profile, resolve_effective_profile
from vocal_analyzer.models.transcription import TranscriptResult
from vocal_analyzer.pipeline import (
    PipelineCapabilities,
    PipelineOutput,
    SpeakerResolver,
    analysis_settings_payload,
    run_analysis_pipeline,
)
from vocal_analyzer.web import results_view


def run_report_stage(
    sound: parselmouth.Sound,
    *,
    config: AnalysisConfig,
    show_classification: bool,
    model: str,
    backend: str,
    alignment_backend: str,
    alignment_language: str,
    transcript: TranscriptResult | None,
    transcript_status: dict[str, Any] | None,
    resolve_speaker: SpeakerResolver,
    progress: Callable[[str], None],
) -> PipelineOutput:
    """Build the report under the current profile overrides."""
    overrides = results_view._preference_overrides()
    profile = resolve_effective_profile(
        get_profile(config.goal_profile), overrides, show_classification=True,
    )
    return run_analysis_pipeline(
        sound, config=config, profile=profile,
        show_classification=show_classification,
        analysis_settings=analysis_settings_payload(
            config, model=model, backend=backend,
            alignment_backend=alignment_backend,
            alignment_language=alignment_language,
        ),
        capabilities=PipelineCapabilities(),
        transcript=transcript, transcript_status=transcript_status,
        alignment_backend=alignment_backend,
        alignment_language=alignment_language,
        resolve_speaker=resolve_speaker, progress=progress,
    )
