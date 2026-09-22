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
from vocal_analyzer.engine.pipeline import (
    PipelineCancelledError,
    PipelineCapabilities,
    analysis_settings_payload,
    resolve_analysis_config,
    run_analysis_pipeline,
)
from vocal_analyzer.exercises.library import present_exercise_library
from vocal_analyzer.models.profiles import BandOverride, get_profile, resolve_effective_profile
from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.summaries.presentation import present_report, present_targets


def _profile(key, preferences):
    overrides = {
        name: BandOverride(low=value.get("low"), high=value.get("high"))
        for name, value in preferences.get("target_overrides", {}).items()
    }
    return resolve_effective_profile(get_profile(key), overrides, show_classification=True)


def present_json(encoded):
    request = json.loads(encoded)
    report = present_report(
        request["report"],
        profile=_profile(request["config"]["goal_profile"], request["preferences"]),
        show_classification=True,
    )
    return json.dumps({"report": report}, allow_nan=False)


def _embedding(value):
    if value is None:
        return None
    values, model_name, model_version = value
    return np.asarray(values, dtype=np.float32), model_name, model_version


def analyze_json(encoded, progress, cancelled):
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
            transcript_status={
                "state": "unavailable",
                "message": "Transcription model is not installed.",
            },
            alignment_backend=alignment_backend,
            alignment_language=alignment_language,
            progress=progress,
            checkpoint=checkpoint,
        )
        return json.dumps({"report": output.report}, allow_nan=False)
    except (AudioLoadError, AudioTooShortError, UnusableAudioError) as error:
        return json.dumps({"error": {"code": "INVALID_AUDIO", "message": str(error)}})
    except PipelineCancelledError:
        return json.dumps({"error": {"code": "CANCELLED", "message": "Analysis cancelled."}})
    except MemoryError:
        return json.dumps(
            {
                "error": {
                    "code": "RESOURCE_EXHAUSTED",
                    "message": "Recording exceeds browser memory.",
                }
            }
        )


def practice_json(encoded):
    request = json.loads(encoded)
    results = [AnalysisResult.from_dict(report["analysis"]) for report in request["reports"][:100]]
    return json.dumps(
        {
            "targets": present_targets(
                _profile(request["config"]["goal_profile"], request["preferences"])
            ),
            "exercises": present_exercise_library(results),
        },
        allow_nan=False,
    )
