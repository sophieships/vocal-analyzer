"""Browser adapter for the shared acoustic pipeline; all inputs are explicit JSON."""

import json
from pathlib import Path

import numpy as np

from vocal_analyzer.engine.audio import (
    AudioLoadError,
    AudioTooShortError,
    UnusableAudioError,
    load_audio,
)
from vocal_analyzer.exercises.library import present_exercise_library
from vocal_analyzer.models.edited_transcript import (
    EditedTranscript,
    PlacedWord,
    apply_transcript_edit,
    utc_now,
)
from vocal_analyzer.models.profiles import (
    BandOverride,
    profile_for,
    resolve_goal_profile,
)
from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.pipeline import (
    PipelineCancelledError,
    PipelineCapabilities,
    ProvenanceInput,
    analysis_settings_payload,
    resolve_analysis_config,
    run_analysis_pipeline,
)
from vocal_analyzer.summaries.presentation import present_report, presented_profile


def _overrides(preferences):
    return {
        name: BandOverride(low=value.get("low"), high=value.get("high"))
        for name, value in preferences.get("target_overrides", {}).items()
    }


def _profile(key, preferences):
    return resolve_goal_profile(
        profile_for(key), _overrides(preferences), show_classification=True
    )


def _provenance(value, preferences, edited):
    """The job's hashes and runtime identity, and the count of edited words when ``edited`` is
    set; absent when a caller other than the worker analyses."""
    if value is None:
        return None
    return ProvenanceInput(
        runtime=value["runtime"],
        input_sha256=value["input_sha256"],
        stored_sha256=value["stored_sha256"],
        profile_overrides=_overrides(preferences),
        rerun_of=value["rerun_of"],
        edited_word_count=None if edited is None else edited.changed_word_count,
    )


def present_json(encoded):
    """Present a saved report against the current goal profile and bands (ADR 0010)."""
    request = json.loads(encoded)
    profile = _profile(request["config"]["goal_profile"], request["preferences"])
    report = present_report(request["report"], profile=profile, show_classification=True)
    return json.dumps(
        {"report": {**report, "presented_profile": presented_profile(profile)}}, allow_nan=False
    )


def _embedding(value):
    if value is None:
        return None
    values, model_name, model_version = value
    return np.asarray(values, dtype=np.float32), model_name, model_version


def analyze_json(encoded, progress, cancelled):
    """Analyze ``request["path"]``; with ``editedTranscript`` (the EditedTranscript contract) the
    report's transcript is the person's edited words."""
    request = json.loads(encoded)

    def checkpoint():
        if cancelled():
            raise PipelineCancelledError()

    try:
        checkpoint()
        settings = request["settings"]
        defaults = request["config"]
        config = resolve_analysis_config(settings, default_goal_profile=defaults["goal_profile"])
        alignment_backend = settings.get("alignment_backend") or "transcript"
        alignment_language = settings.get("alignment_language") or "en"
        resolved = analysis_settings_payload(
            config,
            model=settings.get("model") or defaults["whisper_model"],
            backend=settings.get("backend") or defaults["whisper_backend"],
            alignment_backend=alignment_backend,
            alignment_language=alignment_language,
        )
        edited = request.get("editedTranscript")
        edited = None if edited is None else EditedTranscript.from_dict(edited)
        progress("Decoding source recording")
        sound = load_audio(Path(request["path"]))
        output = run_analysis_pipeline(
            sound,
            config=config,
            profile=_profile(config.goal_profile, request["preferences"]),
            show_classification=True,
            analysis_settings=resolved,
            capabilities=PipelineCapabilities(
                speaker_embedding_unavailable_reason=request.get(
                    "speakerUnavailableReason", "model_not_installed"
                )
            ),
            speaker_embedding=_embedding(request.get("speakerEmbedding")),
            reference_embedding=_embedding(request.get("referenceEmbedding")),
            alignment_backend=alignment_backend,
            alignment_language=alignment_language,
            transcript=None if edited is None else edited.transcript_result(),
            transcript_status=(
                None if edited is None else {"state": "available", "source": "edited"}
            ),
            progress=progress,
            checkpoint=checkpoint,
            provenance=_provenance(request.get("provenance"), request["preferences"], edited),
        )
        return json.dumps({"report": output.report}, allow_nan=False)
    except (AudioLoadError, AudioTooShortError, UnusableAudioError) as error:
        return json.dumps({"error": {"code": "INVALID_AUDIO", "message": str(error)}})
    except PipelineCancelledError:
        return json.dumps({"error": {"code": "CANCELLED", "message": "Analysis canceled."}})
    except MemoryError:
        return json.dumps(
            {
                "error": {
                    "code": "RESOURCE_EXHAUSTED",
                    "message": "Recording exceeds browser memory.",
                }
            }
        )


def exercises_json(encoded):
    request = json.loads(encoded)
    results = [AnalysisResult.from_dict(report["analysis"]) for report in request["reports"][:100]]
    preferences = request["preferences"]
    profile = _profile(request["config"]["goal_profile"], preferences)
    pitch = (preferences.get("target_overrides") or {}).get("pitch") or {}
    library = present_exercise_library(results, profile, pitch_anchor_hz=pitch.get("anchor"))
    return json.dumps(library, allow_nan=False)


def edit_transcript_json(encoded):
    """The edited transcript a recording stores when the person saves ``request["words"]``
    (``apply_transcript_edit``, the installed route's rule): ``previous`` is its stored edit or
    null and ``result`` its report or null. A refused edit answers with the error the route
    gives as a 422, under its code (``web.errors.CODE_VALIDATION_FAILED``)."""
    request = json.loads(encoded)
    previous = request["previous"]
    words = [
        PlacedWord(word["text"], word.get("start"), word.get("end")) for word in request["words"]
    ]
    try:
        edited = apply_transcript_edit(
            None if previous is None else EditedTranscript.from_dict(previous),
            request["result"],
            words,
            edited_at=utc_now(),
        )
    except ValueError as error:
        return json.dumps({"error": {"code": "validation_failed", "message": str(error)}})
    return json.dumps(edited.to_dict(), allow_nan=False)
