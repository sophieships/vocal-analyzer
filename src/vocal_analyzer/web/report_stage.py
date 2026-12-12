"""The installed worker's report stage: one pipeline run stamped with provenance."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import parselmouth

from vocal_analyzer.engine.analyzer import AnalysisConfig
from vocal_analyzer.engine.neural.manifest import compute_sha256
from vocal_analyzer.installed_runtime import runtime_descriptor
from vocal_analyzer.models.profiles import (
    profile_for,
    resolve_goal_profile,
)
from vocal_analyzer.models.transcription import TranscriptResult
from vocal_analyzer.pipeline import (
    PipelineCapabilities,
    PipelineOutput,
    ProvenanceInput,
    SpeakerResolver,
    analysis_settings_payload,
    run_analysis_pipeline,
)
from vocal_analyzer.web import results_view


def run_report_stage(
    sound: parselmouth.Sound,
    audio_path: Path,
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
    rerun_of: str | None,
    input_sha256: str | None,
    edited_word_count: int | None = None,
) -> PipelineOutput:
    """Build the report under the current profile overrides (ADR 0004).

    A first analysis hashes ``audio_path``, the durable copy of the uploaded or
    recorded bytes; a rerun keeps the original session's ``input_sha256``. The
    installed app decodes that file itself, so ``stored_sha256`` is null.
    ``edited_word_count`` is set when ``transcript`` holds the person's edited words.
    """
    if rerun_of is None:
        input_sha256 = compute_sha256(audio_path)
    overrides = results_view._preference_overrides()
    profile = resolve_goal_profile(
        profile_for(config.goal_profile),
        overrides,
        show_classification=True,
    )
    return run_analysis_pipeline(
        sound,
        config=config,
        profile=profile,
        show_classification=show_classification,
        analysis_settings=analysis_settings_payload(
            config,
            model=model,
            backend=backend,
            alignment_backend=alignment_backend,
            alignment_language=alignment_language,
        ),
        capabilities=PipelineCapabilities(),
        transcript=transcript,
        transcript_status=transcript_status,
        alignment_backend=alignment_backend,
        alignment_language=alignment_language,
        resolve_speaker=resolve_speaker,
        progress=progress,
        provenance=ProvenanceInput(
            runtime=runtime_descriptor(),
            input_sha256=input_sha256,
            profile_overrides=overrides,
            rerun_of=rerun_of,
            edited_word_count=edited_word_count,
        ),
    )
