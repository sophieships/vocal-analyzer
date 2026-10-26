"""Browser adapter for the shared acoustic pipeline; all inputs are explicit JSON."""

import base64
import json
from dataclasses import asdict
from pathlib import Path

import numpy as np

from vocal_analyzer.engine.audio import (
    AudioLoadError,
    AudioTooShortError,
    UnusableAudioError,
    load_audio,
)
from vocal_analyzer.exercises.library import present_exercise_library
from vocal_analyzer.models.profiles import BandOverride, get_profile, resolve_effective_profile
from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.pipeline import (
    PipelineCancelledError,
    PipelineCapabilities,
    ProvenanceInput,
    analysis_settings_payload,
    resolve_analysis_config,
    run_analysis_pipeline,
)
from vocal_analyzer.summaries.presentation import present_report, saved_report_profile
from vocal_analyzer.synthesis import SketchUnavailable, SynthesisUnavailable
from vocal_analyzer.synthesis.service import synthesize_sketch
from vocal_analyzer.synthesis.sketch import DEFAULT_DURATION_S


def _overrides(preferences):
    return {
        name: BandOverride(low=value.get("low"), high=value.get("high"))
        for name, value in preferences.get("target_overrides", {}).items()
    }


def _profile(key, preferences):
    return resolve_effective_profile(
        get_profile(key), _overrides(preferences), show_classification=True
    )


def _provenance(value, preferences):
    """The job's hashes and runtime identity; absent when a caller other than the worker analyses."""
    if value is None:
        return None
    return ProvenanceInput(
        runtime=value["runtime"],
        input_sha256=value["input_sha256"],
        stored_sha256=value["stored_sha256"],
        profile_overrides=_overrides(preferences),
        rerun_of=value["rerun_of"],
    )


def present_json(encoded):
    """Present a saved report against the profile its basis selects (ADR 0007, point 4).

    The ``analysis`` basis, the default, is the profile recorded in the report's
    provenance, or the analysed goal profile with the current overrides for a
    report without one; ``current`` is the current goal profile.
    """
    request = json.loads(encoded)
    stored, preferences = request["report"], request["preferences"]
    profile, presented = saved_report_profile(
        stored,
        basis=request.get("basis", "analysis"),
        analysed=_profile(AnalysisResult.from_dict(stored["analysis"]).goal_profile, preferences),
        current=_profile(request["config"]["goal_profile"], preferences),
    )
    report = present_report(stored, profile=profile, show_classification=True)
    return json.dumps({"report": {**report, "presented_profile": presented}}, allow_nan=False)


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
            alignment_backend=alignment_backend,
            alignment_language=alignment_language,
            progress=progress,
            checkpoint=checkpoint,
            provenance=_provenance(request.get("provenance"), request["preferences"]),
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


def exercises_json(encoded):
    request = json.loads(encoded)
    results = [AnalysisResult.from_dict(report["analysis"]) for report in request["reports"][:100]]
    preferences = request["preferences"]
    profile = _profile(request["config"]["goal_profile"], preferences)
    pitch = (preferences.get("target_overrides") or {}).get("pitch") or {}
    library = present_exercise_library(results, profile, pitch_anchor_hz=pitch.get("anchor"))
    return json.dumps(library, allow_nan=False)


def synthesize_json(encoded):
    """Render a sketch; the worker installs klattwerk before the first call."""
    request = json.loads(encoded)
    sketch = request["sketch"]
    try:
        params, wav = synthesize_sketch(
            sketch["kind"],
            report=request.get("report"),
            profile=_profile(request["config"]["goal_profile"], request["preferences"]),
            vowel=sketch.get("vowel"),
            duration_s=sketch.get("duration_s", DEFAULT_DURATION_S),
        )
    except SketchUnavailable as error:
        return json.dumps({"error": {"code": "sketch_unavailable", "message": str(error)}})
    except SynthesisUnavailable as error:
        return json.dumps({"error": {"code": "CAPABILITY_UNAVAILABLE", "message": str(error)}})
    view = asdict(params) | {
        "formants_hz": list(params.formants_hz),
        "bandwidths_hz": list(params.bandwidths_hz),
        "provenance": list(params.provenance),
    }
    return json.dumps(
        {"params": view, "wav_base64": base64.b64encode(wav).decode()}, allow_nan=False
    )
