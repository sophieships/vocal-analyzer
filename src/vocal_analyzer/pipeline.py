"""Shared acoustic, timeline, and report pipeline with explicit adapter inputs."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, field
from typing import Any

import parselmouth

from vocal_analyzer.engine.alignment import (
    DEFAULT_ALIGNMENT_LANGUAGE,
    AlignmentBackendError,
    AlignmentUnavailableError,
    build_alignment_data,
)
from vocal_analyzer.engine.analyzer import (
    AnalysisConfig,
    AnalysisWorkspace,
    SpeakerEmbeddingData,
    analyze_workspace,
    prepare_analysis_workspace,
)
from vocal_analyzer.engine.method_versions import (
    ALIGNMENT_METHOD_VERSIONS,
    ANALYSIS_METHOD_VERSIONS,
    CONDITIONAL_METHOD_FIELDS,
    READING_VOWELS_METHOD_VERSION,
    TRANSCRIPT_EDIT_METHOD_VERSION,
    method_version,
)
from vocal_analyzer.engine.neural.speaker_similarity import (
    SpeakerOutcome,
    SpeakerReference,
    resolve_speaker_similarity,
)
from vocal_analyzer.engine.timeline import extract_timeline_from_workspace
from vocal_analyzer.engine.transcript_cleanup import find_non_speech_spans
from vocal_analyzer.models.profiles import BandOverride, VoiceGoalProfile
from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.models.timeline import (
    AlignmentData,
    AlignmentLayerState,
    SegmentLayerStatus,
    TimelineData,
)
from vocal_analyzer.models.transcription import TranscriptResult
from vocal_analyzer.summaries.passage_vowels import reading_vowels
from vocal_analyzer.summaries.presentation import (
    FRONTEND_RANGES,
    present_metrics,
    present_summary,
    serialize_range,
)
from vocal_analyzer.summaries.timeline_resonance import present_f1_f3_resonance
from vocal_analyzer.visualizations.vowel_charts import render_vowel_bars_svg, render_vowel_space_svg

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PipelineCapabilities:
    """Adapter-resolved reasons for optional inference that cannot run."""

    speaker_embedding_unavailable_reason: str = "model_not_downloaded"


@dataclass(frozen=True)
class PipelineOutput:
    report: dict[str, Any]
    speaker_embedding: SpeakerEmbeddingData | None


@dataclass(frozen=True)
class ProvenanceInput:
    """What the adapter knows about a report's origin (ADR 0004).

    ``runtime`` is the adapter's runtime descriptor; ``profile_overrides`` are the
    band overrides already applied to the profile the pipeline receives.
    ``edited_word_count`` is set when the transcript is the person's edited words (the
    count of words Whisper did not write there) and None when it came from Whisper.
    """

    runtime: Mapping[str, Any]
    input_sha256: str | None = None
    stored_sha256: str | None = None
    profile_overrides: Mapping[str, BandOverride] = field(default_factory=dict)
    rerun_of: str | None = None
    edited_word_count: int | None = None


SpeakerResolver = Callable[[AnalysisWorkspace], tuple[SpeakerEmbeddingData | None, SpeakerOutcome]]


class PipelineCancelledError(Exception):
    """The adapter cancelled the current analysis generation."""


def _unavailable_alignment_data(
    *,
    requested_backend: str,
    language: str,
    state: AlignmentLayerState = "unavailable",
    reason: str,
    message: str,
) -> AlignmentData:
    status = SegmentLayerStatus(state=state, reason=reason, message=message)
    return AlignmentData(
        backend_name=None,
        requested_backend=requested_backend,
        language=language,
        word_status=status,
        phone_status=status,
        vowel_status=status,
    )


def _safe_build_alignment_data(
    *,
    transcript: TranscriptResult | None,
    requested_backend: str,
    language: str,
) -> AlignmentData:
    """Build alignment payloads without relabeling alignment failures."""
    try:
        if requested_backend != "transcript":
            logger.info(
                "Alignment backend %r unavailable, using transcript timing.",
                requested_backend,
            )
        return build_alignment_data(
            transcript=transcript,
            requested_backend=requested_backend,
            language=language,
        )
    except (AlignmentBackendError, AlignmentUnavailableError) as exc:
        logger.info("Alignment unavailable for report: %s", exc)
        return _unavailable_alignment_data(
            requested_backend=requested_backend,
            language=language,
            reason="alignment_unavailable",
            message=str(exc),
        )
    except Exception:
        logger.exception("Alignment payload construction failed.")
        return _unavailable_alignment_data(
            requested_backend=requested_backend,
            language=language,
            state="error",
            reason="alignment_error",
            message="Alignment failed, so aligned segment layers are unavailable.",
        )


def _attach_alignment_to_timeline(
    timeline: TimelineData,
    alignment_data: AlignmentData,
) -> None:
    timeline.word_segments = list(alignment_data.word_segments)
    timeline.phone_segments = list(alignment_data.phone_segments)
    timeline.vowel_segments = list(alignment_data.vowel_segments)


def _supplied_speaker_similarity(
    config: AnalysisConfig,
    sample_rate_hz: int,
    *,
    capabilities: PipelineCapabilities,
    speaker_embedding: SpeakerEmbeddingData | None,
    reference_embedding: SpeakerEmbeddingData | None,
) -> SpeakerOutcome:
    """Compare embeddings an adapter computed before the analysis."""

    def load_reference(name: str) -> tuple[SpeakerReference | None, str | None]:
        if reference_embedding is None:
            return None, "enrollment_not_found"
        return SpeakerReference(name, reference_embedding), None

    return resolve_speaker_similarity(
        method=config.speaker_similarity_method,
        reference_name=config.speaker_reference_name,
        sample_rate_hz=sample_rate_hz,
        embedding_unavailable=lambda: (
            None
            if speaker_embedding is not None
            else capabilities.speaker_embedding_unavailable_reason
        ),
        load_reference=load_reference,
        compute_embedding=lambda: (speaker_embedding, None),
    )


def run_analysis_pipeline(
    sound: parselmouth.Sound,
    *,
    config: AnalysisConfig,
    profile: VoiceGoalProfile,
    show_classification: bool,
    analysis_settings: dict[str, Any],
    capabilities: PipelineCapabilities,
    transcript: TranscriptResult | None = None,
    transcript_status: dict[str, Any] | None = None,
    alignment: AlignmentData | None = None,
    alignment_backend: str = "transcript",
    alignment_language: str = DEFAULT_ALIGNMENT_LANGUAGE,
    speaker_embedding: SpeakerEmbeddingData | None = None,
    reference_embedding: SpeakerEmbeddingData | None = None,
    resolve_speaker: SpeakerResolver | None = None,
    progress: Callable[[str], None] | None = None,
    checkpoint: Callable[[], None] | None = None,
    provenance: ProvenanceInput | None = None,
) -> PipelineOutput:
    """Run one complete report within a single Praat workspace.

    Callbacks may raise ``PipelineCancelledError`` between stages. Native model and
    enrollment loading belongs in ``resolve_speaker``; browser callers supply
    inference outputs and capability reasons directly. With ``provenance`` the
    report carries a ``provenance`` block beside ``analysis``.
    """

    def stage(message: str) -> None:
        if checkpoint is not None:
            checkpoint()
        if progress is not None:
            progress(message)

    stage("Extracting pitch, formants, HNR...")
    workspace = prepare_analysis_workspace(sound, config=config)
    if checkpoint is not None:
        checkpoint()
    if resolve_speaker is not None:
        speaker_embedding, similarity = resolve_speaker(workspace)
    else:
        similarity = _supplied_speaker_similarity(
            config,
            workspace.audio_info.sample_rate,
            capabilities=capabilities,
            speaker_embedding=speaker_embedding,
            reference_embedding=reference_embedding,
        )
    alignment_data = (
        alignment
        if alignment is not None
        else _safe_build_alignment_data(
            transcript=transcript,
            requested_backend=alignment_backend,
            language=alignment_language,
        )
    )
    analysis_kwargs: dict[str, Any] = {
        "config": config,
        "transcript_segments": transcript.segments if transcript is not None else None,
        "speaker_similarity_outcome": similarity,
    }
    if alignment_data.phone_segments:
        analysis_kwargs["aligned_phone_segments"] = alignment_data.phone_segments
    if alignment_data.vowel_segments or alignment_data.backend_name == "ctc_wav2vec2":
        analysis_kwargs["aligned_vowel_segments"] = alignment_data.vowel_segments
    result = analyze_workspace(workspace, **analysis_kwargs)
    selected_formant_ceiling = workspace.selected_formant_ceiling_hz
    pitch_median = result.pitch.median
    stage("Building timeline data...")
    timeline = extract_timeline_from_workspace(workspace)
    _attach_alignment_to_timeline(timeline, alignment_data)
    transcript_data = None
    if transcript is not None:
        if result.voiced_times is None:
            logger.error(
                "Rehydration landmine hit: AnalysisResult.voiced_times "
                "sidecar is missing on a live analysis result. This indicates a "
                "bug in the analyzer pipeline — voiced_times should always be "
                "populated by the pitch frame track during fresh analysis.",
            )
            transcript_status = {
                "state": "error",
                "message": (
                    "Internal error: analysis state is incomplete "
                    "(voiced_times sidecar missing). Please retry the "
                    "analysis; if the problem persists, re-record the audio."
                ),
            }
        else:
            transcript.non_speech_spans = find_non_speech_spans(
                result.voiced_times,
                transcript.segments,
            )
            try:
                from vocal_analyzer.engine.vowel_formants import (
                    extract_segment_formants,
                )

                vowel_formants = extract_segment_formants(
                    workspace.sound,
                    transcript.segments,
                    result.voiced_times,
                    max_formant=selected_formant_ceiling,
                    pitch_median_hz=pitch_median,
                    formant_obj=(
                        workspace.formant_analysis.formant
                        if workspace.formant_analysis is not None
                        else None
                    ),
                    ceiling_hz=selected_formant_ceiling,
                )
                transcript.vowel_formants = vowel_formants
                transcript_data = transcript.to_dict()
            except Exception:
                logger.exception("Segment-formant extraction failed.")
                transcript_status = {
                    "state": "error",
                    "message": (
                        "Segment-level formants failed, so these results do "
                        "not include transcript data."
                    ),
                }

    timeline_payload = timeline.to_dict()
    report = {
        "analysis": result.to_dict(),
        "analysis_settings": dict(analysis_settings),
        "timeline": timeline_payload,
        "alignment": alignment_data.to_dict(),
        "transcript": transcript_data,
        "transcript_status": transcript_status,
        **present_metrics(result, profile),
        # The in-flight job view serves this report verbatim, so it carries the field that
        # saved-session reads recompute from the stored timeline.
        **present_f1_f3_resonance({"timeline": timeline_payload}),
        "metric_evidence": {
            name: evidence.to_dict() for name, evidence in result.metric_evidence.items()
        },
        "summary": present_summary(result, profile, show_classification=show_classification),
        "ranges": {name: serialize_range(rng) for name, rng in FRONTEND_RANGES.items()},
        "vowel_space_svg": render_vowel_space_svg(result) or None,
        "vowel_bars_svg": render_vowel_bars_svg(result) or None,
    }
    if provenance is not None:
        report["provenance"] = provenance_block(
            result,
            analysis_settings=analysis_settings,
            profile=profile,
            provenance=provenance,
        )
        if alignment_data.backend_name == "ctc_wav2vec2":
            versions = report["provenance"]["method_versions"]
            versions["ctc_wav2vec2"] = ALIGNMENT_METHOD_VERSIONS["ctc_wav2vec2"]
            if analysis_settings.get("passage_text"):
                versions["reading_vowels"] = READING_VOWELS_METHOD_VERSION
    if analysis_settings.get("passage_text"):
        report["reading_vowels"] = asdict(reading_vowels(result, alignment_data, analysis_settings))
    if checkpoint is not None:
        checkpoint()
    return PipelineOutput(report=report, speaker_embedding=speaker_embedding)


def provenance_block(
    result: AnalysisResult,
    *,
    analysis_settings: Mapping[str, Any],
    profile: VoiceGoalProfile,
    provenance: ProvenanceInput,
) -> dict[str, Any]:
    """Build a report's provenance block (ADR 0004).

    Every versioned field of ``result`` gets an explicit method-version entry, so a
    field at method 1 reads "1" instead of being absent.
    """
    engine_versions = result.analysis_method_version
    method_versions = engine_versions if isinstance(engine_versions, dict) else {}
    explicit = {
        name: method_version(dict(method_versions), name)
        for name in (*ANALYSIS_METHOD_VERSIONS, *CONDITIONAL_METHOD_FIELDS)
    }
    block: dict[str, Any] = {
        "method_versions": explicit | dict(method_versions),
        "analysis_settings": dict(analysis_settings),
        "input_sha256": provenance.input_sha256,
        "stored_sha256": provenance.stored_sha256,
        "runtime": dict(provenance.runtime),
        "profile": {
            "key": profile.key,
            "target_bands": {
                metric: {"low": band.low, "high": band.high}
                for metric, band in profile.target_bands.items()
            },
            "target_directions": dict(profile.target_directions),
            "overrides": {
                metric: {"low": override.low, "high": override.high}
                for metric, override in provenance.profile_overrides.items()
            },
        },
    }
    if provenance.rerun_of is not None:
        block["rerun_of"] = provenance.rerun_of
    # A report analyzed with Whisper's words has no transcript_source (the six fields of
    # ADR 0004 stay as they were); one analyzed with the person's edited words names them.
    if provenance.edited_word_count is not None:
        block["transcript_source"] = "edited"
        block["edited_word_count"] = provenance.edited_word_count
        block["method_versions"]["transcript_edit"] = TRANSCRIPT_EDIT_METHOD_VERSION
    return block


def analysis_settings_payload(
    config: AnalysisConfig,
    *,
    model: str,
    backend: str,
    passage_text: str | None = None,
    passage_id: str | None = None,
    alignment_backend: str = "transcript",
    alignment_language: str = DEFAULT_ALIGNMENT_LANGUAGE,
) -> dict[str, object]:
    """Record resolved analysis inputs using the submission field names.

    ``max_formant_hz`` is null when the analyzer chooses the formant ceiling itself.
    """
    return {
        **({"passage_id": passage_id} if passage_id else {}),
        **({"passage_text": passage_text} if passage_text else {}),
        "pitch_floor": config.pitch_floor,
        "pitch_ceiling": config.pitch_ceiling,
        "max_formant_hz": config.max_formant,
        "preprocess": config.preprocess,
        "formant_mode": config.formant_mode,
        "adaptive_pitch": config.adaptive_pitch,
        "optimize_formant_ceiling": config.optimize_formant_ceiling,
        "goal_profile": config.goal_profile,
        "sibilant_method": config.sibilant_method,
        "speaker_similarity_method": config.speaker_similarity_method,
        "speaker_reference": config.speaker_reference_name,
        "model": model,
        "backend": backend,
        "alignment_backend": alignment_backend,
        "alignment_language": alignment_language,
    }


def resolve_analysis_config(
    settings: Mapping[str, Any],
    *,
    default_goal_profile: str,
) -> AnalysisConfig:
    """Resolve validated application settings against an explicit profile default."""
    fields = (
        "pitch_floor",
        "pitch_ceiling",
        "formant_mode",
        "adaptive_pitch",
        "optimize_formant_ceiling",
        "preprocess",
        "sibilant_method",
        "speaker_similarity_method",
        "setup_fingerprint",
    )
    values = {key: settings[key] for key in fields if settings.get(key) is not None}
    if settings.get("passage_text"):
        # Passage measurements always add to the whole-recording continuity baseline.
        values["formant_mode"] = "both"
    if settings.get("max_formant_hz") is not None:
        values["max_formant"] = settings["max_formant_hz"]
    values["goal_profile"] = settings.get("goal_profile") or default_goal_profile
    reference = settings.get("speaker_reference")
    if reference is not None:
        values["speaker_reference_name"] = reference
        if settings.get("speaker_similarity_method") is None:
            values["speaker_similarity_method"] = "cosine"
    return AnalysisConfig(**values)
