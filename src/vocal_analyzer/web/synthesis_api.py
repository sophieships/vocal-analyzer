"""HTTP adapter for measurement and target synthesis sketches."""

import asyncio
import base64

from fastapi import APIRouter

from vocal_analyzer.models.profiles import PITCH_METRIC, RESONANCE_METRIC
from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.summaries.presentation import target_band
from vocal_analyzer.synthesis import (
    SketchUnavailable,
    SynthesisUnavailable,
    match_tilt,
    render_sketch,
    sketch_from_result,
    sketch_from_targets,
)
from vocal_analyzer.web import analysis_runtime
from vocal_analyzer.web.dto.synthesis import SketchParamsView, SketchRequest, SketchView
from vocal_analyzer.web.errors import (
    CODE_SKETCH_UNAVAILABLE,
    CODE_SYNTHESIS_UNAVAILABLE,
    ApiError,
    RaisedApiError,
)
from vocal_analyzer.web.results_view import _current_effective_profile

synthesis_router = APIRouter()


@synthesis_router.post("/synthesis/sketch", response_model=SketchView)
async def synthesize_sketch(request: SketchRequest) -> SketchView:
    return await asyncio.to_thread(_synthesize_sketch_sync, request)


def _synthesize_sketch_sync(request: SketchRequest) -> SketchView:
    try:
        if request.kind == "take":
            assert request.session_id is not None
            job = analysis_runtime._load_saved_session(request.session_id)
            assert job.result is not None
            result = AnalysisResult.from_dict(job.result["analysis"])
            params = sketch_from_result(result, duration_s=request.duration_s)
        else:
            profile = _current_effective_profile()
            params = sketch_from_targets(
                target_band(profile, PITCH_METRIC),
                target_band(profile, RESONANCE_METRIC),
                vowel=request.vowel,
                duration_s=request.duration_s,
            )
        params = match_tilt(params)
        wav = render_sketch(params)
        return SketchView(
            params=SketchParamsView.from_params(params),
            wav_base64=base64.b64encode(wav).decode(),
        )
    except SynthesisUnavailable as exc:
        raise RaisedApiError(
            ApiError(
                code=CODE_SYNTHESIS_UNAVAILABLE,
                message=str(exc),
                status=503,
            )
        ) from exc
    except SketchUnavailable as exc:
        raise RaisedApiError(
            ApiError(
                code=CODE_SKETCH_UNAVAILABLE,
                message=str(exc),
                status=422,
            )
        ) from exc
